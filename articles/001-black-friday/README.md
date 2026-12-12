# Article 001 — The Black Friday Experiment

Status: In progress. Formal local experiments verified; managed AWS validation and publication remain pending.

Working title: *It Was Black Friday. One Product Left. Two Customers Bought It. How?*

## Reader promise

A beginner-to-intermediate developer should understand how a simple inventory update can fail under concurrency, why a local lock stops protecting the whole system when instances multiply, and how DynamoDB conditional writes and transactions address different parts of the problem.

The incident is fictional; formal evidence comes from a controlled local lab. Managed AWS validation remains pending. The article is an engineering investigation rather than a generic tutorial or a database performance comparison.

## Proposed narrative

1. Introduce the last-unit purchase problem.
2. Derive a few intuitive business requirements.
3. Reproduce the race condition in a simple application.
4. Try a local lock and show its limitation across instances.
5. Introduce conditional updates and demonstrate the remaining order-write failure.
6. Use an atomic transaction to preserve both changes.
7. Present actual results, lessons, cost considerations and limitations.

Keep mathematical explanations accessible: remaining units plus newly sold units should equal initial stock. Performance is optional context, not the central claim. Use short code excerpts and diagrams rather than reproducing the entire lab. Avoid implying a fictional incident happened in production or that the final lab is production-ready.

## Supporting material

- [Lab and implementation record](../../labs/black-friday-concurrency/README.md)
- [Experiment plan](../../labs/black-friday-concurrency/experiments/README.md)
- [Local reproduction guide](../../labs/black-friday-concurrency/docs/reproduction.md)
- [Results organization](../../labs/black-friday-concurrency/experiments/results/README.md)
- [Approved AWS infrastructure plan](../../labs/black-friday-concurrency/infrastructure/README.md)
- [Verified formal local results](../../labs/black-friday-concurrency/experiments/results/local/formal/formal-20261212T125716Z-3fQwq4/README.md)

The final title, diagrams, publication link, date, measured results and reproducible commit/tag will be added when available. The primary publication will be on AWS Builder Center. No private program materials or internal reporting details belong here.
