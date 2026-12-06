import type { Metadata } from "next";
import Link from "next/link";
import Header from "@/components/Header";
import Footer from "@/components/Footer";

export const metadata: Metadata = {
  title: "Engineering Team | MegasMoves",
  description:
    "Meet Musrif Abhinav and explore his work on the MegasMoves runtime, developer tools and device integrations.",
  alternates: { canonical: "https://megasmoves.io/company" },
};

const organization = {
  "@context": "https://schema.org",
  "@type": "Organization",
  name: "Amretra Dynamics",
  url: "https://amretra.com/",
  member: {
    "@type": "Person",
    name: "Musrif Abhinav",
    jobTitle: "Independent software engineer",
    url: "https://abhinavmusrif.me/",
    sameAs: [
      "https://www.linkedin.com/in/abhinavmusrif",
      "https://github.com/abhinavmusrif",
    ],
  },
};

export default function TeamPage() {
  return (
    <div className="site-surface min-h-screen">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(organization) }}
      />
      <Header />
      <main className="mx-auto max-w-6xl px-6 py-16 md:py-24">
        <p className="eyebrow">AMRETRA DYNAMICS / PEOPLE</p>
        <h1 className="mt-5 max-w-5xl text-5xl font-extrabold tracking-[-0.06em] md:text-7xl">
          Engineering <span className="text-[var(--accent)]">team.</span>
        </h1>
        <p className="mt-6 max-w-3xl text-lg leading-8 text-[var(--text-soft)]">
          Amretra Dynamics develops MegasMoves in Hyderabad, India. The project connects AI agents to local tools and devices.
        </p>

        <section
          aria-labelledby="engineer-name"
          className="mt-14 rounded-xl border border-[var(--line-strong)] bg-[var(--surface-1)] p-7 md:p-10"
        >
          <p className="eyebrow">Product engineering</p>
          <h2 id="engineer-name" className="mt-4 text-3xl font-extrabold tracking-tight">
            Musrif Abhinav
          </h2>
          <p className="mt-2 font-semibold text-[var(--accent)]">
            Independent software engineer
          </p>
          <p className="mt-6 max-w-3xl leading-8 text-[var(--text-soft)]">
            Musrif Abhinav works on backend systems and developer tools. On MegasMoves,
            he connects Python and TypeScript services to Linux systems and Android devices.
          </p>
          <div className="mt-8 flex flex-wrap gap-x-7 gap-y-4 text-sm font-semibold">
            <a href="https://abhinavmusrif.me/" className="text-[var(--accent)] underline underline-offset-4">
              Engineering portfolio
            </a>
            <a href="https://www.linkedin.com/in/abhinavmusrif" className="text-[var(--accent)] underline underline-offset-4">
              LinkedIn profile
            </a>
            <a href="https://github.com/abhinavmusrif" className="text-[var(--accent)] underline underline-offset-4">
              GitHub profile
            </a>
          </div>
        </section>

        <section aria-labelledby="about-heading" className="mt-12 max-w-3xl border-t border-[var(--line)] pt-10">
          <h2 id="about-heading" className="text-2xl font-bold">Company and product</h2>
          <p className="mt-4 leading-8 text-[var(--text-soft)]">
            Amretra Dynamics develops software tools for devices and developer
            workflows. MegasMoves is its open-source SI-agent product with
            permission-aware local tools, task context and native-device
            integrations. Product features and release availability are
            described separately and are not represented as a finished
            commercial release here.
          </p>
          <div className="mt-6 flex flex-wrap gap-x-7 gap-y-4 text-sm font-semibold">
            <a href="https://amretra.com/" className="text-[var(--accent)] underline underline-offset-4">
              Amretra Dynamics website
            </a>
            <a href="https://github.com/Amretra-Dynamics/megasmoves" className="text-[var(--accent)] underline underline-offset-4">
              MegasMoves public source
            </a>
            <Link href="/download/" className="text-[var(--accent)] underline underline-offset-4">
              Verified release information
            </Link>
          </div>
        </section>

        <section aria-labelledby="contact-heading" className="mt-12 max-w-3xl border-t border-[var(--line)] pt-10">
          <h2 id="contact-heading" className="text-2xl font-bold">Business enquiries</h2>
          <p className="mt-4 leading-8 text-[var(--text-soft)]">
            For product or company enquiries concerning MegasMoves, contact{" "}
            <a href="mailto:master@megasmoves.io" className="font-semibold text-[var(--accent)] underline underline-offset-4">
              master@megasmoves.io
            </a>.
          </p>
        </section>
      </main>
      <Footer />
    </div>
  );
}
