# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Megas Moves Physical autonomous 14-step engineering runtime.

Reuses EnvironmentAdapter, EngineeringContextStore, EngineeringTaskGraph,
MatterPkg EngineeringResolver, ModelProvider, ToolRegistry, ProgressLoopDetector,
ExecutionCheckpoint, and VerificationReport.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import uuid
from typing import Any

from matterpkg.resolver.resolver import EngineeringResolver
from megas.adapters.base import EnvironmentAdapter
from megas.context.fabric import EngineeringContextStore
from megas.execution.roles import ROLES
from megas.models.provider import (
    LOCAL_BRIDGE_REQUEST_LIMIT,
    ModelCutOff,
    ModelOutOfTime,
    ModelProvider,
    parse_tool_arguments,
)
from megas.planning.task_graph import EngineeringTaskGraph, EngineeringTaskNode
from megas.recovery.checkpoint import ExecutionCheckpoint, ProgressLoopDetector
from megas.tools.registry import ToolRegistry
from megas.verification.engine import VerificationReport, verify_cross_discipline_consistency

WRAP_UP_PROMPT = {
    "role": "user",
    "content": "Time budget for this step is reached. Stop calling tools and return your concise answer now.",
}
MAX_REPAIR_ROUNDS = 2
MIN_STEP_SEC = 45.0
FINAL_MARGIN_SEC = 180.0
MAX_EMPTY_NUDGES = 2
MAX_TURNS_PER_STEP = 80


class MegasPhysicalRuntime:
    """Autonomous engineering execution engine.

    Set max_replies or MEGAS_MAX_REPLIES for a capped model bridge. One reply
    normally counts one call to provider.complete. The local CLI bridge has
    a separate request ceiling that also counts HTTP retries. Other providers
    keep the original role and wall-clock limits unless explicitly capped.
    """

    def __init__(
        self,
        adapter: EnvironmentAdapter,
        provider: ModelProvider,
        *,
        resolver: EngineeringResolver | None = None,
        checkpoint_path: str | Path | None = None,
        max_repair_rounds: int = MAX_REPAIR_ROUNDS,
        max_turns_per_step: int = MAX_TURNS_PER_STEP,
        max_replies: int | None = None,
        environment_name: str = "ple",
    ):
        self.mission_id = f"mission_{uuid.uuid4().hex[:12]}"
        self.adapter = adapter
        self.provider = provider
        self.resolver = resolver or EngineeringResolver(environment=environment_name)
        self.context = EngineeringContextStore(self.mission_id)
        self.plan = EngineeringTaskGraph(mission_id=self.mission_id)
        self.verifier = VerificationReport(self.mission_id)
        self.checkpoint = ExecutionCheckpoint(mission_id=self.mission_id, stage="initialized")
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else None
        self.loop_detector = ProgressLoopDetector()
        self.max_repair_rounds = max_repair_rounds
        self.max_turns_per_step = max_turns_per_step
        if max_replies is None and os.environ.get("MEGAS_MAX_REPLIES"):
            max_replies = int(os.environ["MEGAS_MAX_REPLIES"])
        if max_replies is not None and (type(max_replies) is not int or max_replies < 1):
            raise ValueError("max_replies must be a positive integer")
        self.local_bridge = getattr(provider, "local_bridge", False) is True
        if self.local_bridge:
            max_replies = min(max_replies or LOCAL_BRIDGE_REQUEST_LIMIT, LOCAL_BRIDGE_REQUEST_LIMIT)
        self.max_replies = max_replies
        self.replies_used = 0
        self._direct_mode = False
        self.tools = ToolRegistry(adapter, self.resolver, self.context, self.plan, self.verifier)
        self.tools.inline_schemas_only = self.local_bridge
        self.mcp_note = ""
        self.stage_history: list[str] = []

    def _record_stage(self, stage: str) -> None:
        self.stage_history.append(stage)
        self.checkpoint.stage = stage
        if stage in ("verification_failed", "verification_uncertain"):
            self.checkpoint.failed_steps.append({"stage": "verify", "status": self.verifier.overall_status()})
        elif stage not in self.checkpoint.completed_steps:
            self.checkpoint.completed_steps.append(stage)
        self.checkpoint.deliverables_written = list(self.tools.files_written)
        self.checkpoint.task_graph_snapshot = self.plan.snapshot()
        self.checkpoint.verification_summary = self.verifier.to_dict()
        if self.checkpoint_path:
            self.checkpoint.save(self.checkpoint_path)

    def _init_lifecycle_graph(self, instruction: str) -> None:
        """Seed the 14-step engineering lifecycle skeleton if empty."""
        self.context.ingest_document("evaluator://task/instruction", instruction, trust="evaluator_task")
        self.context.record_item("requirements", {"id": "mission", "description": instruction[:500]}, source_ref="evaluator://task/instruction", status="confirmed")
        steps = [
            ("intake", "Receive engineering assignment and inspect files/tools", "common", []),
            ("analyze", "Identify deliverables, constraints, standards, and unknowns", "common", ["intake"]),
            ("plan", "Construct dependency-aware engineering plan and resolve MatterPkg", "common", ["analyze"]),
            ("execute", "Execute calculations and generate requested deliverables", "cross_discipline", ["plan"]),
            ("verify", "Independently verify numerical, physical, cross-discipline, and artifact checks", "cross_discipline", ["execute"]),
            ("complete", "Reconcile deliverables and submit final engineering summary", "common", ["verify"]),
        ]
        for nid, obj, disc, deps in steps:
            self.plan.add_node(EngineeringTaskNode(id=nid, objective=obj, discipline=disc, dependencies=deps))

    def _turn_limit(self, role_id: str) -> int:
        """Carry unused replies forward while reserving review and repair capacity."""
        if self.max_replies is None:
            return self.max_turns_per_step
        limit = self.max_replies
        if self._direct_mode:
            # A small budget goes to producing and checking the deliverables first.
            reserve = 2 if limit >= 6 and self.max_repair_rounds and "execution_completed" not in self.stage_history else 0
        elif role_id == "execution_specialist" and "execution_completed" in self.stage_history:
            reserve = 2  # recheck and final reconciliation
        elif role_id == "verification_engineer" and any(s.startswith("repair_round_") for s in self.stage_history):
            reserve = 1
        elif role_id == "final_reviewer":
            reserve = 0
        else:
            reserve = int(limit * ROLES[role_id].time_share_end)
        return max(0, min(self.max_turns_per_step, limit - self.replies_used - reserve))

    async def _run_role_loop(
        self,
        role_id: str,
        messages: list[dict[str, Any]],
        *,
        wrap_up_at_remaining: float,
        read_only: bool,
        set_final: bool = False,
    ) -> str:
        role_tools = self.tools.defs_for_role(read_only=read_only)
        offered = {tool["function"]["name"] for tool in role_tools}
        self.loop_detector.reset()
        self.tools.reset_role_read_cache()
        turn_limit = self._turn_limit(role_id)
        ceiling = self.replies_used + turn_limit

        def charge_request() -> bool:
            if self.replies_used >= ceiling:
                raise ModelOutOfTime("Step request budget reached")
            self.replies_used += 1
            return self.replies_used < ceiling

        transport = {"charge_request": charge_request} if self.local_bridge else {}
        stalled_turns = 0
        delivery_reminder = False
        nudges = 0
        head = ""
        for turn in range(turn_limit):
            if self.replies_used >= ceiling:
                return head
            left = self.adapter.time_left()
            if left is not None and left <= 5.0:
                return head
            time_wrap = left is not None and left <= wrap_up_at_remaining + 5.0
            # With only one execution turn, allow a final batch of writes.
            last_turn = self.replies_used + 1 == ceiling and (turn > 0 or read_only)
            # Keep the last execution slot writable for declared outputs.
            # Shell-generated files may exist without a recorded write yet.
            needs_delivery = role_id == "execution_specialist" and not read_only and any(
                path not in self.tools.files_written for path in self.tools.artifact_requirements
            )
            wrap_up = time_wrap or (last_turn and not needs_delivery) or stalled_turns >= 2
            if last_turn and needs_delivery and not wrap_up and not delivery_reminder:
                messages.append({
                    "role": "user",
                    "content": "Last execution turn. Batch outstanding required writes or verify files already "
                               "produced by scripts. Preserve valid work. Report gaps rather than inventing data.",
                })
            if wrap_up and messages[-1:] != [WRAP_UP_PROMPT]:
                messages.append(dict(WRAP_UP_PROMPT))
            # A wrap-up may borrow only a short response window from the next role.
            reserve = 0.0 if left is None else (max(5.0, left - 15.0) if time_wrap else wrap_up_at_remaining)
            try:
                if not self.local_bridge:
                    charge_request()
                reply = await self.provider.complete(
                    messages,
                    role_tools,
                    tool_choice="none" if wrap_up else "auto",
                    time_left_fn=self.adapter.time_left,
                    reserve_sec=reserve,
                    on_log=self.adapter.log,
                    on_usage=self.adapter.usage,
                    **transport,
                )
            except (ModelCutOff, ModelOutOfTime) as exc:
                await self.adapter.log(f"{role_id} stopped cleanly: {exc}")
                return head
            parsed_args = [parse_tool_arguments(c) for c in reply.calls.values()]
            if reply.text or reply.calls:
                messages.append(reply.to_message())
            if wrap_up and reply.calls:
                for call in reply.calls.values():
                    messages.append({"role": "tool", "tool_call_id": call["id"], "content": "error: step closed"})
            text = (head + reply.text).strip()
            if set_final and text and hasattr(self.adapter, "final_message"):
                setattr(self.adapter, "final_message", text)
            if (needs_delivery and not wrap_up and not delivery_reminder and not reply.calls
                    and text and reply.finish != "length" and self.replies_used < ceiling):
                delivery_reminder = True
                messages.append({
                    "role": "user",
                    "content": "Some declared outputs lack a confirmed write. Verify any already generated "
                               "and save outstanding results at the requested paths now if supported by evidence. "
                               "If blocked, explain the gap. Do not create placeholders.",
                })
                continue
            if wrap_up or not reply.calls:
                if wrap_up or (text and reply.finish != "length") or nudges >= MAX_EMPTY_NUDGES:
                    return text
                nudges += 1
                head = text
                messages.append({
                    "role": "user",
                    "content": (
                        "Continue where your reply was cut off; write large artifacts with write_file."
                        if reply.finish == "length"
                        else "Continue and finish with your concise answer."
                    ),
                })
                continue
            nudges = 0
            head = ""
            stalled_calls = 0
            for call, args in zip(reply.calls.values(), parsed_args):
                canon = json.dumps(args, sort_keys=True) if isinstance(args, dict) else str(args)
                left = self.adapter.time_left()
                if call["name"] not in offered:
                    result = "error: tool unavailable for this role"
                elif left is not None and left <= wrap_up_at_remaining + 1.0:
                    result = "error: skipped because the step budget expired"
                elif isinstance(args, dict):
                    if read_only and call["name"] == "bash":
                        args = {k: v for k, v in args.items() if k != "outputs"}
                    result = await self.tools.execute(call["name"], args, reserve_sec=wrap_up_at_remaining)
                else:
                    result = args
                # Distinct inspections and successful calculations are progress too.
                # The independent identical-call guard still catches repeated reads.
                progress = not result.startswith("error:") and (
                    call["name"] != "bash" or result.startswith("exit code 0\n")
                )
                # Polling the same operation can yield legitimately new measurements.
                loop_state = self.loop_detector.record_call(call["name"], canon + "\n" + result, made_progress=progress)
                if loop_state["stalled"]:
                    stalled_calls += 1
                    result += f"\n[LOOP GUARD: {loop_state['reason']} Change strategy, verify current files, or conclude.]"
                    await self.adapter.log(f"loop guard triggered in {role_id}: {loop_state['reason']}")
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            stalled_turns = stalled_turns + 1 if stalled_calls == len(reply.calls) else 0
            if stalled_calls:
                messages.append({
                    "role": "user",
                    "content": "Loop guard triggered due to repeated identical calls or lack of progress. Switch approach or finalize with current evidence.",
                })
            left = self.adapter.time_left()
            remaining = ceiling - self.replies_used
            hints = [f"{remaining} replies left in step"]
            if left is not None:
                hints.append(f"{max(0, int(left - wrap_up_at_remaining))} seconds")
            if role_id == "execution_specialist":
                pending = [p for p in self.tools.artifact_requirements if p not in self.tools.files_written]
                if pending:
                    hints.append(f"{len(pending)} outputs awaiting write or verification: {pending[:6]}"[:600])
                if remaining <= 3:
                    hints.append("Prioritize finishing all required files. Batch remaining writes and checks now.")
            messages[-1]["content"] += "\n[" + " | ".join(hints) + "]"
            self.provider.compact_messages(messages)
        return head

    async def solve(self, instruction: str) -> str:
        total_time = self.adapter.time_left()

        def until_share(share: float) -> float:
            if total_time is None:
                return 0.0
            return min(total_time * share, max(0.0, total_time - 1.0))

        def has_time(wrap_up_at: float) -> bool:
            left = self.adapter.time_left()
            replies_available = self.max_replies is None or self.replies_used < self.max_replies
            return replies_available and (left is None or (left - wrap_up_at) >= MIN_STEP_SEC)

        # Step 1-2: Intake & MCP discovery
        self._init_lifecycle_graph(instruction)
        self.mcp_note = await self.tools.discover_mcp()
        if self.local_bridge:
            self.mcp_note += "\nUse at most 16 function calls per reply. Follow the smaller role budget when shown."
        self.plan.mark_status("intake", "completed", evidence_ref=f"mcp_tools:{len(self.tools.mcp_tools)}")
        self._record_stage("intake_completed")

        # Short-budget fast path: for tiny tasks (e.g., smoke tests with < 600s) use direct execution + deterministic verification
        direct_mode = (total_time is not None and total_time < 600.0) or (
            self.max_replies is not None and self.max_replies < 12
        )
        self._direct_mode = direct_mode
        finish_margin = FINAL_MARGIN_SEC if total_time is None else min(FINAL_MARGIN_SEC, total_time * 0.15)
        self.tools.finish_margin_sec = finish_margin

        brief = ""
        plan_text = ""
        if not direct_mode:
            # Step 3-5: Project Analyst (deliverables, constraints, standards, unknowns)
            analyst_role = ROLES["project_analyst"]
            analyst_msgs = [
                {"role": "system", "content": analyst_role.system_prompt.format(workdir=self.adapter.workdir, mcp_note=self.mcp_note)},
                {"role": "user", "content": instruction},
            ]
            brief = await self._run_role_loop(
                "project_analyst", analyst_msgs, wrap_up_at_remaining=until_share(analyst_role.time_share_end), read_only=True
            )
            self.plan.mark_status("analyze", "completed", evidence_ref="role:project_analyst")
            self._record_stage("analysis_completed")

            # Step 6-7: Chief Engineer (task graph + MatterPkg resolution)
            chief_role = ROLES["chief_engineer"]
            if has_time(until_share(chief_role.time_share_end)):
                chief_msgs = [
                    {"role": "system", "content": chief_role.system_prompt.format(workdir=self.adapter.workdir, mcp_note=self.mcp_note)},
                    {"role": "user", "content": f"## Task\n{instruction}\n\n## Project Analysis\n{brief}"},
                ]
                plan_text = await self._run_role_loop(
                    "chief_engineer", chief_msgs, wrap_up_at_remaining=until_share(chief_role.time_share_end), read_only=False
                )
            self.plan.mark_status("plan", "completed", evidence_ref="role:chief_engineer")
            self._record_stage("planning_completed")
        else:
            self.plan.mark_status("analyze", "completed", evidence_ref="fast_path")
            self.plan.mark_status("plan", "completed", evidence_ref="fast_path")

        # Step 8-9: Execution Specialist (engineering calculations & deliverable generation)
        exec_role = ROLES["execution_specialist"]
        exec_prompt = instruction
        if brief or plan_text:
            exec_prompt += f"\n\n## Project Analysis\n{brief}\n\n## Engineering Plan\n{plan_text}"
        if self.tools.artifact_requirements:
            exec_prompt += f"\n\n## Planned deliverables\n{list(self.tools.artifact_requirements)}"
        exec_msgs = [
            {"role": "system", "content": exec_role.system_prompt.format(workdir=self.adapter.workdir, mcp_note=self.mcp_note)},
            {"role": "user", "content": exec_prompt},
        ]
        summary = await self._run_role_loop(
            "execution_specialist",
            exec_msgs,
            wrap_up_at_remaining=finish_margin if direct_mode else until_share(exec_role.time_share_end),
            read_only=False,
            set_final=True,
        )
        self.plan.mark_status("execute", "completed", evidence_ref=f"files:{len(self.tools.files_written)}")
        self._record_stage("execution_completed")

        # Step 10-12: Deterministic verification + Independent Verification Engineer + Repair Loop
        await self._refresh_deterministic_verification()

        ver_role = ROLES["verification_engineer"]
        # Short tasks retain the single-role path. Permit one targeted fix
        # only if actual deterministic failures exist and time remains.
        repair_limit = min(1, self.max_repair_rounds) if direct_mode else self.max_repair_rounds
        previous_gaps: set[str] = set()
        for round_idx in range(repair_limit + 1):
            verdict = ""
            if not direct_mode:
                # The last permitted repair still gets a fresh review. Reserve
                # time for summary submission even if the first review runs long.
                review_reserve = max(finish_margin, until_share(ver_role.time_share_end))
                if round_idx or not has_time(review_reserve):
                    review_reserve = finish_margin
                if not has_time(review_reserve) or not self._turn_limit("verification_engineer"):
                    self.verifier.independent_review_verdict = "UNCERTAIN"
                    self.verifier.independent_review_notes = "No time for independent review of latest outputs."
                    break
                self.verifier.independent_review_verdict = None
                self.verifier.independent_review_notes = ""
                review_prompt = (
                    f"## Task\n{instruction}\n\n## Engineering Plan\n{plan_text}\n\n"
                    f"## Paths to verify (including declared outputs)\n{self.tools.verification_paths}\n\n"
                    f"## Specialist Summary\n{summary}\n\n"
                    f"## Deterministic Verification Snapshot\n{self.verifier.review_snapshot()}"
                )
                ver_msgs = [
                    {"role": "system", "content": ver_role.system_prompt.format(workdir=self.adapter.workdir, mcp_note=self.mcp_note)},
                    {"role": "user", "content": review_prompt},
                ]
                verdict = await self._run_role_loop(
                    "verification_engineer",
                    ver_msgs,
                    wrap_up_at_remaining=review_reserve,
                    read_only=True,
                )
                normalized = verdict.strip("*_. \r\n\t").upper()
                self.verifier.independent_review_verdict = (
                    "PASS" if normalized == "PASS" else ("UNCERTAIN" if normalized in ("", "UNCERTAIN") else "FAIL")
                )
                self.verifier.independent_review_notes = verdict[:4000]
                await self.adapter.log(f"verification round {round_idx + 1}: {self.verifier.independent_review_verdict}")
            failures = [c for c in self.verifier.checks if c.status == "failed"]
            failures.extend(c for c in self.verifier.checks if c.status == "uncertain" and c.hard_constraint)
            if not failures and (direct_mode or self.verifier.independent_review_verdict == "PASS"):
                break
            if round_idx == repair_limit or not has_time(finish_margin) or not self._turn_limit("execution_specialist"):
                break

            gaps = {c.check_id for c in failures}
            repeated = bool(gaps & previous_gaps)
            previous_gaps = gaps
            details = "\n".join(f"{c.check_id} [{c.status}]: {c.summary[:500]}" for c in failures)[:6000]
            review_type = "Deterministic" if direct_mode else "Independent"
            prompt = (
                f"{review_type} verification round {round_idx + 1} reported gaps:\n{verdict[:4000]}\n\n"
                f"Deterministic checks needing attention:\n{details or 'None'}\n\n"
                "Preserve passing results. Fix each reported gap, reopen the files, verify and summarize."
            )
            if repeated:
                prompt += " Some checks failed again. Inspect the saved values and change the repair approach."
            # Avoid replaying very large command arguments and old tool results
            # across repairs. Keep the complete task and plan, and start a clean
            # exchange without editing signed messages or orphaning tool IDs.
            if sum(len(json.dumps(m, ensure_ascii=False)) for m in exec_msgs[2:]) > 48_000:
                handoff = (
                    f"{exec_prompt}\n\n## Latest summary\n{summary[:4000]}\n\n"
                    f"## Current paths\n{self.tools.verification_paths}\n\n"
                    "Use read_file and context_query for the current evidence.\n" + prompt
                )
                exec_msgs = [exec_msgs[0], {"role": "user", "content": handoff}]
            else:
                exec_msgs.append({"role": "user", "content": prompt})

            reserve = finish_margin
            if not direct_mode and has_time(finish_margin + MIN_STEP_SEC + 15.0):
                reserve += MIN_STEP_SEC + 15.0
            summary = await self._run_role_loop(
                "execution_specialist", exec_msgs, wrap_up_at_remaining=reserve, read_only=False, set_final=True,
            ) or summary
            if not direct_mode:
                self.verifier.independent_review_verdict = "UNCERTAIN"
                self.verifier.independent_review_notes = "Repair awaiting fresh review."
            await self._refresh_deterministic_verification()
            self._record_stage(f"repair_round_{round_idx + 1}")

        self._record_verification_status()
        self._record_stage("verification_completed")

        # Step 13-14: Final Reviewer reconciliation (when time permits and not trivial direct mode)
        final = summary or getattr(self.adapter, "final_message", "") or ""
        if not direct_mode and self.tools.verification_paths and has_time(finish_margin):
            rev_role = ROLES["final_reviewer"]
            rev_msgs = [
                {"role": "system", "content": rev_role.system_prompt},
                {"role": "user", "content": (
                    f"## Task\n{instruction}\n\n"
                    f"## Paths to reconcile (including declared outputs)\n{self.tools.verification_paths}\n\n"
                    f"## Verification Report\n{self.verifier.review_snapshot()}\n\n"
                    f"## Draft Summary\n{final}"
                )},
            ]
            reviewed = await self._run_role_loop(
                "final_reviewer",
                rev_msgs,
                wrap_up_at_remaining=min(finish_margin, until_share(rev_role.time_share_end)),
                read_only=True,
                set_final=True,
            )
            if reviewed:
                final = reviewed
        # Final reviewers can request extra checks on a declared deliverable.
        self._record_verification_status()
        status = self.verifier.overall_status()
        # A terse model PASS must not conceal a failed or missing deliverable.
        # Also return useful evidence when the last reply was a batch of writes.
        if status != "passed" and final.strip("*_. \r\n\t").upper() in ("", "PASS", "PASSED", "VERIFIED", "COMPLETE"):
            open_checks = [
                f"{c.check_id} ({c.status})" for c in self.verifier.checks
                if c.status in ("failed", "uncertain")
            ]
            details = ", ".join(open_checks[:6]) or self.verifier.independent_review_notes[:500]
            final = f"Verification {status}. {details}".strip()
        elif not final and self.tools.files_written:
            final = "Files checked: " + ", ".join(self.tools.files_written)
        if final and hasattr(self.adapter, "final_message"):
            setattr(self.adapter, "final_message", final)
        self.plan.mark_status("complete", "completed" if status == "passed" else "blocked", evidence_ref=f"overall:{status}")
        self._record_stage("completed" if status == "passed" else f"verification_{status}")
        return final

    def _record_verification_status(self) -> None:
        status = self.verifier.overall_status()
        state = {"passed": "verified", "failed": "failed", "uncertain": "blocked"}[status]
        self.plan.mark_status("verify", state, evidence_ref=f"overall:{status}")

    async def _refresh_deterministic_verification(self) -> None:
        """Re-run cross-discipline, per-artifact, and citation-register checks cleanly (no stale failures)."""
        self.verifier.checks = [
            c for c in self.verifier.checks
            if c.check_id != "cross_discipline:conflicts"
            and not c.check_id.startswith("artifact:")
            and not c.check_id.startswith("register:")
        ]
        self.verifier.add(verify_cross_discipline_consistency(self.context.indexes["conflicting_information"]))
        for path in self.tools.verification_paths:
            await self.tools.check_artifact(path, replace=False)
        for key in self.tools.register_requirements:
            await self.tools.check_register(key, replace=False)
