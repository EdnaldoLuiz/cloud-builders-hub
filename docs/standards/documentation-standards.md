# Documentation standards

Version: 0.1 — proposed community standard.

## Purpose

Make every contribution understandable, reproducible, safe to run, and useful beyond its original article or event. Start with the problem and learning objectives, then explain requirements, alternatives, AWS services, implementation, evidence, and limitations.

## Organization

| Directory | Content |
| --- | --- |
| `projects/` | Evolving applications and their architecture |
| `labs/` | Focused, independently reproducible experiments |
| `articles/` | Publication index and supporting material |
| `events/` | Session materials, exercises and versioned references |
| `resources/` | Learning paths, guides and references |
| `docs/` | Public standards, methodology and templates |

Keep code and raw evidence in their owning project or lab. Link to them from articles and events instead of duplicating them. Use a Git tag or commit permalink for reproducible published examples.

## Language and formatting

- Use English for directory names, code identifiers and commits. Technical documentation defaults to English; Portuguese (pt-BR) is welcome for student-facing materials. Add a short summary or translation when it improves accessibility.
- Use lowercase kebab-case for directories and filenames, except conventional names such as README.md.
- Use Markdown headings in order, fenced code blocks with language identifiers, relative links inside the repository, and descriptive captions or alternative text for diagrams.
- Keep explanations concise. Explain acronyms on first use and why each AWS service was chosen; avoid presenting a service as a solution without context.
- Give each project or lab its own README. For larger documents, split details into a local docs/ directory.

## Status and evidence

Use one of: Planned, In progress, Verified, Published, or Archived, as applicable. Do not label unfinished work as verified.

Distinguish hypotheses, illustrative examples, estimated costs, measured results, and documented service behavior. Never invent metrics or imply that a simulated incident occurred in production. Record test date, versions, environment, configuration, workload, repetitions and relevant limitations. Preserve scripts and sanitized raw results where practical; report failures and unexpected outcomes as well as successes.

When using an emulator, label its results as local and avoid claiming they establish managed-service performance or behavior. Validate service-specific claims against official documentation or a controlled AWS test when needed.

## Reproducibility and safety

Each runnable contribution must document prerequisites, supported versions, exact setup and test commands, expected outcomes, and cleanup. Prefer local or free learning options where appropriate. Distinguish required AWS accounts and permissions from optional cloud deployments.

For AWS resources, explain region, required IAM permissions, billable resources, estimated costs with assumptions and date, and teardown verification. Never promise that Free Tier or budgets guarantee zero charges.

Use synthetic data, placeholders, example environment files, and least-privilege access. Do not commit credentials, personal data, private reports, internal AWS materials or confidential program communications. Link only to authorized public resources. Respect third-party licenses and attribution.

## Templates

- [Project README](../templates/project.md)
- [Lab README](../templates/lab.md)
- [Experiment record](../templates/experiment.md)
- [Article supporting material](../templates/article.md)
- [Event material](../templates/event.md)

Use the relevant template as a starting point, not as bureaucracy. Remove irrelevant sections or explain why they do not apply. Templates contain prompts; published documentation must not leave misleading placeholders.

## Review before merging

- [ ] Problem, intended audience and learning outcome are clear.
- [ ] Status and claims match the actual implementation and evidence.
- [ ] Setup, test commands, links and cleanup have been checked where applicable.
- [ ] Architecture choices, limitations and cost assumptions are explained.
- [ ] No confidential material, credentials, personal data or unlicensed assets are included.
- [ ] Related projects, articles and events link to the correct version.

This is a community-authored standard, not an official AWS policy. Update it through pull requests as we learn.
