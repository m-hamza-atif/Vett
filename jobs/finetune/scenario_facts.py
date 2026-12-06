"""Hypothetical findings for scoring exercises. Never ingest these into the knowledge base."""

FINDINGS = {
    "demand_pain": (
        "Independent interviews and usage logs contradict the proposed need. The target users report their existing workflow meets their needs and none requested a replacement.",
        "One interviewee mentioned a minor inconvenience once. They estimated it costs under five minutes and have no plans to change their workflow.",
        "One pilot user showed a recent failure that cost two hours of rework. No other user has reported the problem so far.",
        "Three unrelated target users independently reported the same problem occurring each month. Its cost has not been measured.",
        "Independent users described the same recurring problem in two separate communities. Several pay for separate tools and maintain manual workarounds.",
        "Twelve unrelated target users documented the same severe weekly failure across three channels. Their records show two to four staff hours lost per occurrence.",
    ),
    "competition": (
        "Two dominant incumbents already offer the same workflow to this segment. Existing multi-year contracts and proprietary exports make switching expensive.",
        "A directory search and five buyer interviews found six strong vendors offering the same workflow to the same users.",
        "The review found three established alternatives, and two pilot users identified a narrow segment their current tools serve poorly.",
        "Comparing direct alternatives revealed scope to enter because existing tools cover most use cases but lack strong support for the target segment.",
        "The search found one limited direct product. Interviews confirmed standard data exports and no long-term contracts for the target users.",
        "A search across vendor lists, repositories, and interviews with five prospective users found no direct provider. The users currently rely on portable spreadsheets.",
    ),
    "differentiation": (
        "A side-by-side test found the existing product already supplies the same core workflow and features to the same users.",
        "The prototype changes colors, button placement, and branding, while the workflow and results are identical to a current product.",
        "The prototype adds a quick-export shortcut to the existing workflow, but the two test users were unsure they would use it.",
        "Small campus clubs need to schedule around room availability in the same flow. The tested tools lack that feature for this audience.",
        "A pilot of the distinct import workflow reduced manual steps from ten to three for the target user. This result comes from one pilot.",
        "Three independent pilot groups confirmed the same unmet handoff need. Their logs measured a 50 percent reduction in rework using the new workflow.",
    ),
    "feasibility": (
        "The required device is unavailable, and the smallest acceptable build needs more than three times the student's total available hours.",
        "The plan exceeds the hours available by about half and relies on an integration skill the team has not acquired.",
        "The full scope exceeds the available hours and one essential dependency is unproven. Significant features would need to be removed for the core build to fit.",
        "A task breakdown puts the core work just within the available hours using the student's current skills, leaving very little margin for testing.",
        "The task breakdown fits the available hours with time for testing. The team already has the needed skills, and a trial validated the main integration.",
        "A prototype has confirmed every essential dependency. The task breakdown leaves a quarter of the team's available hours as contingency.",
    ),
    "risk": (
        "The required dataset is legally unavailable for this use, and the workflow cannot operate without it.",
        "The prototype exposes sensitive records to unrelated users. The team found no plausible way to change that architecture in scope.",
        "Sensitive data and a revocable third-party integration are essential. Proposed mitigation exists but has not been tested.",
        "The team identified foreseeable privacy and dependency risks. Assigned owners have feasible access controls and export plans.",
        "Access restrictions, retention, and export controls were tested. Only small, documented availability risks remain.",
        "The assessment verified the licensed non-personal inputs, confirmed the offline dependencies, and found negligible legal, privacy, safety, and dependency exposure.",
    ),
    "learning": (
        "The student can only change existing labels. The work uses none of their learning goals, and they will have no artifact they can demonstrate.",
        "The student will follow a routine setup checklist. Their contribution is repetitive and the demo scarcely shows it.",
        "The student will practice one target skill with a worked template, while the rest of the implementation is supplied.",
        "The student will implement and demonstrate a working feature that exercises one skill named in their goals.",
        "The student will own the API and data pipeline, demonstrating two target skills with reproducible tests and a documented demo.",
        "The student will own several unfamiliar design tasks and ship a polished, reproducible artifact with before-and-after performance measurements.",
    ),
}


REVIEW_FINDINGS = {
    "demand_pain": (
        "A month-long observation found the proposed failure never happened. Interviewed users prefer their current method and see no benefit in replacing it.",
        "One user mentioned occasional annoyance with the workflow. They reported no lost time or missed tasks.",
        "A site lead documented a single failure that delayed a handoff by an afternoon. Recurrence has not been investigated.",
        "Separate interviews with four users uncovered the same failure at the end of each reporting cycle.",
        "Two industry forums contain reports from different teams about the repeated failure. Affected teams subscribe to add-ons and maintain scripts to get around it.",
        "Eight teams shared weekly incident records from two separate platforms. The recurring problem costs the teams a median of four work hours each week.",
    ),
    "competition": (
        "Most buyers use one of two platforms that already cover this workflow. Migration needs costly retraining and customer records have no export option.",
        "The comparison matrix lists five mature products that provide the proposed functions to the same customer group, and buyers can trial each easily.",
        "Four established products cover most workflows. Interviews found a smaller segment they overlook because the products require minimum team sizes.",
        "Several products sell to these users, but their integrations are incomplete and their sales coverage excludes smaller teams.",
        "The market scan found only two rudimentary tools that each cover part of the work. Buyers can export their records and switch without a contract penalty.",
        "Independent searches of product directories and customer groups found no product offering that workflow. Users maintain interchangeable CSV files and own their data.",
    ),
    "differentiation": (
        "The comparison verified that a current vendor has every proposed feature for the same customer group and delivers the same outcome.",
        "The proposal offers a new theme and layout. Testing showed the same input steps, workflow and output as the existing product.",
        "The only new capability is an optional filter preset. A trial could not establish whether it saves meaningful time.",
        "Volunteer event organizers need a single screen for both signups and availability. None of the reviewed tools supports that combination for this group.",
        "A field pilot compared the new reconciliation flow against the current process and found it reduced duplicate entries by one third.",
        "Independent reconciliation logs from three customers confirm that the unmet feature avoids duplicate work and reduces weekly staff time by at least eight hours.",
    ),
    "feasibility": (
        "The project depends on hardware the student cannot access, and no substitute can reproduce the required workflow.",
        "The remaining semester hours cover roughly half the implementation estimate. The team also lacks a required deployment skill.",
        "The estimate can fit only if the team removes two significant features, and a required third-party integration has not been proven.",
        "The team tested the core dependency and estimates the minimum scope fits the profile's available hours with about two hours of slack.",
        "The team has demonstrated the required skills and verified the main dependency. The planned workload reserves a week for writing and running tests.",
        "All dependencies ran successfully on the available laptop. The breakdown shows the team can deliver the scope with a 30 percent time reserve.",
    ),
    "risk": (
        "The review confirmed the feature cannot operate without personal records that the project has no legal basis to process.",
        "Testing exposed a serious access-control failure affecting confidential data. The team found no mitigation that works within its architecture.",
        "The plan depends on a third party with changing terms and uses sensitive metadata. Alternatives and privacy controls have yet to be tested.",
        "A risk review identified access and vendor-availability concerns. Owners have feasible plans for permissions and a replacement integration.",
        "Permission checks and backup restoration passed. The review documents a remaining short outage risk and a tested recovery procedure.",
        "Checks found no sensitive information, validated the data license, and confirmed operation without external accounts or dependencies that can be revoked.",
    ),
    "learning": (
        "The deliverable is a copied configuration. The student will add no project work tied to their target skills and will have nothing new to demonstrate.",
        "The student will repeatedly import records and take screenshots. The work leaves little room to show a technical decision.",
        "The student can practice one target skill by modifying a supplied component, while teammates own the design and demonstration.",
        "The student will build a tested prototype that demonstrates a single target skill end to end.",
        "The student will design a database and implement a client, then provide a reproducible demo and automated checks for both target skills.",
        "The student will learn several unfamiliar engineering skills, own the major design decisions, and publish a polished demonstration backed by measured results.",
    ),
}
