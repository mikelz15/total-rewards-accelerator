import type { Metadata } from "next";
import Link from "next/link";
import { DesignPartnerForm } from "@/components/DesignPartnerForm";

export const metadata: Metadata = {
  title: "Design Partner Year · Total Rewards Accelerator",
  description:
    "Design Partner Year from Total Rewards Accelerator. Applications open December 1, 2026. Winners announced January 2, 2027.",
};

export default function ContestPage() {
  return (
    <div className="mx-auto max-w-3xl px-5 py-10">
      <h1 className="text-3xl font-semibold tracking-tight text-slate-900">
        Design Partner Year
      </h1>
      <p className="mt-1 text-sm leading-relaxed text-slate-500">
        Applications open December 1, 2026. Applications close December 31, 2026. Winners are announced January 2, 2027.{" "}
        <Link href="#official-rules" className="font-medium text-teal-700 hover:underline">
          Official Rules (Draft)
        </Link>
      </p>

      <figure className="mt-8">
        <video
          className="w-full rounded-xl border border-slate-200 shadow-sm"
          controls
          preload="metadata"
          playsInline
          poster="/films/tra-hero-contest-v2.jpg"
          src="/films/tra-hero-contest-v2.mp4"
        />
        <figcaption className="mt-2 text-sm text-slate-500">What TRA does, in about 70 seconds.</figcaption>
      </figure>

      <div className="mt-12 space-y-10 text-lg leading-relaxed text-slate-700">
        <section>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">The program</h2>
          <p className="mt-2">
            Selected companies will be recognized as Design Partners and invited to participate in the program.
            Recognition as a Design Partner and related program participation only. No cash prize or other prize of material value.
            This is a selective program, not a raffle. Applications open December 1, 2026. Applications close December 31, 2026. Winners are announced January 2, 2027.
          </p>
        </section>

        <section>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">To apply</h2>
          <p className="mt-2">Submit the following:</p>
          <ul className="mt-4 list-disc space-y-2 pl-5">
            <li>Company name, industry, HQ or primary work state(s), and approximate headcount in scope</li>
            <li>Your name, title, work email, and role in the decision (decision-maker, influencer, or researcher); phone is optional</li>
            <li>Name and title of the executive sponsor (comp, Total Rewards, or HR leader)</li>
            <li>Your primary HRIS or payroll system, how you handle comp today (spreadsheets, tools, or both), and how messy your exports are</li>
            <li>Your top problem: merit cycle hours, pay equity or EPA readiness, messy HRIS data, offer competitiveness, or job architecture</li>
            <li>When your next merit cycle or comp review happens (month or quarter)</li>
            <li>How you will measure success (hours saved, cycle time, audit readiness, or your own measure)</li>
            <li>Whether you would consider a paid Design Partnership or a short pilot if not selected</li>
            <li>Optional: budget path in the next 90 days, which module you would start with, and Denver / Front Range presence</li>
            <li>Confirmation that you have tried the sample-data demo at totalrewardsaccelerator.com, and that you commit to the winner obligations below if selected</li>
            <li><strong>A short paragraph (100–150 words) answering: “What will you do with the extra time TRA saves you?”</strong></li>
          </ul>
          <p className="mt-3">
            Guidance for the paragraph: TRA is built so no comp action takes more than three clicks. Tell us where the time you save on merit cycles, data cleanup, or equity work will go instead. Be specific (coaching managers, fixing job architecture, closing pay gaps, improving offers, etc.). We are looking for real plans. Your answer may be quoted, with permission, if selected.
          </p>
          <DesignPartnerForm />
        </section>

        <section>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">What winners commit to</h2>
          <ul className="mt-4 list-disc space-y-2 pl-5">
            <li>A 30-minute kickoff and a monthly 30-minute feedback session</li>
            <li>Using TRA in at least one live comp cycle or review during the year</li>
            <li>Tracking before-and-after numbers on time spent and steps taken</li>
            <li>Participating in a case study at the end of the year (can be anonymized)</li>
            <li>Sharing feedback on features and workflow that shapes the product roadmap</li>
            <li>Allowing anonymized, aggregated usage insights to improve the product</li>
            <li>Optional: logo or reference call (with your approval)</li>
          </ul>
        </section>

        <section>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Selection and non-winners</h2>
          <p className="mt-2">
            Selection is based on fit, specificity of the time-savings plan, willingness to contribute feedback and a case study, and overall readiness. Top-scoring applicants who do not win are offered a paid pilot or Design Partnership conversation. Everyone else receives continued access to the demo and updates.
          </p>
        </section>

        <section>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Design Partnership (available now)</h2>
          <p className="mt-2">
            The Design Partnership is a custom build: a version of Total Rewards Accelerator configured to your workflows and scenarios, integrated into your HRIS and HCM platforms. Projects run three to six months — organizations with 10,000 or more employees should plan on six — and most of that time goes to the work that makes the system stick: your workflows and processes, documented and approved across every persona and stakeholder. That front-loaded alignment is what makes the build-out itself quick.
          </p>
        </section>

        <section>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Fine print</h2>
          <p className="mt-2">
            TRA outputs are decision support; you remain responsible for pay decisions and compliance. Official rules are in the{" "}
            <Link href="#official-rules" className="font-medium text-teal-700 hover:underline">
              Official Rules (Draft)
            </Link>{" "}
            section on this page. Questions: use the contact path shown in the product or LinkedIn.
          </p>
        </section>

        <section id="official-rules" className="scroll-mt-8">
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Official Rules (Draft)</h2>
          <p className="mt-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-base font-medium text-amber-950">
            Draft — pending attorney review.
          </p>
          <p className="mt-6 font-semibold text-slate-900">
            NO PURCHASE NECESSARY. A purchase does not improve chances of selection.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">1. Sponsor</h3>
          <p className="mt-2">
            This program is sponsored by Michael Lopez, operating as Total Rewards Accelerator, 1346 S Eliot St, Denver, CO 80219 (the “Sponsor”).
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">2. Eligibility</h3>
          <p className="mt-2">
            The program is open only to legal residents of the 50 United States and the District of Columbia who are 18 years of age or older at the time of entry. Employees of the Sponsor and its affiliates, and their immediate family members and household members, are not eligible. Void where prohibited.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">3. Entry period</h3>
          <p className="mt-2">
            Applications open on December 1, 2026, and close on December 31, 2026, at 11:59 PM Mountain Time. Winners are selected and announced on January 2, 2027. Early submissions received before December 1, 2026 are saved as early interest only and will be treated as official applications once the entry period opens on December 1.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">4. How to enter</h3>
          <p className="mt-2">
            Entry is through the application form on this page during the entry period. Incomplete, late, or automated entries may be rejected. NO PURCHASE NECESSARY. A purchase does not improve chances of selection.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">5. Prize</h3>
          <p className="mt-2">
            Recognition as a Design Partner and related program participation only. No cash prize or other prize of material value.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">6. Selection and notification</h3>
          <p className="mt-2">
            The Sponsor selects participants at its discretion based on fit with the program. The Sponsor’s decisions are final in all matters relating to this program. Winners are notified by email at the address provided on the entry form. If a selected participant does not respond within seven (7) days of the Sponsor’s notification, or is found to be ineligible, the Sponsor may select an alternate.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">7. Tax</h3>
          <p className="mt-2">
            Because there is no prize of material value, no tax consequences are expected for winners. Participants are responsible for any taxes that do apply.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">8. Release and limitation of liability</h3>
          <p className="mt-2">
            By entering, you release the Sponsor and its officers, employees, and agents from any claims, losses, or damages arising out of or relating to this program or your participation in it, to the fullest extent permitted by law. The Sponsor is not responsible for lost, late, incomplete, or misdirected entries, or for technical failures or other circumstances beyond its reasonable control.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">9. Publicity</h3>
          <p className="mt-2">
            By entering, you consent to the Sponsor’s use of your name, company name, and likeness for program promotion, where allowed by law, without further compensation.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">10. Right to cancel or modify</h3>
          <p className="mt-2">
            The Sponsor may cancel, suspend, or modify the program if fraud, technical failures, or other circumstances beyond its reasonable control corrupt the administration, security, or proper conduct of the program.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">11. Privacy</h3>
          <p className="mt-2">
            Information you submit with your entry is handled as described in the site{" "}
            <Link href="/privacy" className="font-medium text-teal-700 hover:underline">
              Privacy Policy
            </Link>
            .
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">12. Governing law</h3>
          <p className="mt-2">
            These Official Rules are governed by the laws of the State of Colorado, without regard to conflict-of-law rules. Except where prohibited, any dispute arising out of this program will be resolved in the state or federal courts located in Colorado.
          </p>

          <h3 className="mt-8 text-xl font-semibold tracking-tight text-slate-900">13. Official Rules and winners list</h3>
          <p className="mt-2">
            To request a copy of these Official Rules or a list of winners (available after January 2, 2027), contact the Sponsor at 1346 S Eliot St, Denver, CO 80219.
          </p>
        </section>
      </div>

      <p className="mt-12 text-base">
        <Link href="/" className="font-medium text-teal-700 hover:underline">
          ← Back to home
        </Link>
        <span className="mx-2 text-slate-300">·</span>
        <Link href="/pricing" className="font-medium text-teal-700 hover:underline">
          Pricing
        </Link>
        <span className="mx-2 text-slate-300">·</span>
        <Link href="/about" className="font-medium text-teal-700 hover:underline">
          About
        </Link>
      </p>
    </div>
  );
}
