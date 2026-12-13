# Black Friday Concurrency Lab

Status: In progress — local implementation, smoke and formal local measurements verified; managed AWS validation pending.

## Problem and learning objective

In a fictional Black Friday sale, two customers try to buy the last unit of a product. Both receive a purchase confirmation. How can a store prevent overselling when requests are concurrent and the application scales horizontally?

This investigation is intended for students and beginner-to-intermediate developers. It explains race conditions, the limits of process-local locks, and how Amazon DynamoDB conditional updates and transactions can preserve inventory and order consistency. PostgreSQL and other databases can also solve this problem; this is not a comparative database benchmark.

## Requirements and scope

| ID | Requirement |
| --- | --- |
| RF01 | Retrieve a product and its available stock. |
| RF02 | Purchase exactly one unit per request. |
| RF03 | Persist confirmed orders. |
| RF04 | List confirmed orders. |
| RF05 | List products and current stock for the storefront (approved scope extension). |
| RN01 | Confirm a purchase only when stock is available. |
| RN02 | Each confirmed purchase consumes one unit. |
| RN03 | Stock must never be negative. |
| RN04 | Sales must not exceed initial stock; no replenishment during a run. |
| RN05 | Stock reductions and order creation must remain consistent. |
| RNF01 | Preserve the business rules under concurrent purchases. |
| RNF02 | Preserve correctness with multiple application instances. |
| RNF03 | Make purchase outcomes and stored data observable for verification. |

In scope: a small four-product storefront, individual product pages, a separate experiment monitor, purchases, inventory, orders, concurrency, multiple instances and reproducible tests. Out of scope: authentication, customers, payments, prices as business data, carts, shipping, coupons, replenishment during experiments, caching, messaging, microservices, CI/CD and comprehensive performance analysis.

## Architecture

One layered Spring Boot application serves static HTML, CSS and JavaScript from `src/main/resources/static/` and exposes a REST API. The browser uses same-origin HTTP requests. The API can be tested without the UI. Controllers receive requests, services apply business rules, repositories interact with DynamoDB, and models/DTOs represent data. No business state lives exclusively in application memory.

```mermaid
flowchart LR
    B[Browser / HTTP test client] --> A[Spring Boot: static UI + REST API]
    A --> P[(Products)]
    A --> O[(Orders)]
```

Multiple replicas use the same database and purchase strategy. Locally, run two independent JVMs or containers. AWS validation uses the managed database and, where useful, temporary EC2 instances with an Application Load Balancer. Auto Scaling is optional and not needed to prove the lock limitation.

### Data model

Two tables with simple string partition keys and no secondary indexes:

| Table | Attributes |
| --- | --- |
| Products | productId (PK, string), name (string), stock (number) |
| Orders | orderId (PK, string), productId (string), createdAt (UTC ISO 8601 string) |

Each order represents one purchased unit. A generated unique order ID identifies it. Listing orders may use a paginated Scan over the small dedicated lab dataset. Use consistent reads when checking final state, after all operations complete.

### API contracts

| Method and path | Request | Success |
| --- | --- | --- |
| GET /api/products | No body | 200; array of products |
| GET /api/lab/info | No body | 200; active strategy on the responding server |
| GET /api/products/{id} | Product ID in path | 200; productId, name, stock |
| POST /api/orders | JSON: {"productId":"headphone-001"} | 201; orderId, productId, createdAt |
| GET /api/orders | No body | 200; array of orders |

Errors use a JSON code and message: 400 invalid input, 404 missing product, 409 out of stock, 500 unexpected failure, 503 temporary unavailability or unresolved transaction contention. Do not classify every transaction cancellation as out of stock. Confirm purchases only after persistence succeeds. Ambiguous responses and HTTP request idempotency are acknowledged limitations.

The storefront lists products and links to individual purchase views. A separate experiment monitor displays stock and confirmed orders for the selected product. A visible environment indicator is optional. No frontend framework, public reset endpoint or runtime strategy switch. A separate administrative script prepares dedicated lab data.

### Technology and configuration

- Java 25 LTS (Amazon Corretto), Spring Boot 4.0.10, Maven 3.9.11 via Maven Wrapper 3.3.4 (only-script).
- AWS SDK for Java v2 (BOM 2.59.16) and direct DynamoDbClient, not JPA or a third-party abstraction.
- Spring MVC, validation and essential JUnit integration/concurrency tests.
- Docker Compose and DynamoDB Local. Java concurrency utilities and HTTP client; k6 only if justified.
- SDK and Maven versions are pinned; DynamoDB Local 3.3.1 and AWS CLI 2.31.0 container tags are pinned. No Terraform or CloudWatch setup initially.

Two independent startup settings:

| Setting | Values | Default in completed lab |
| --- | --- | --- |
| SPRING_PROFILES_ACTIVE | local, aws | local |
| LAB_PURCHASE_STRATEGY | naive, local-lock, conditional, transactional | transactional |

The local profile uses an explicit local endpoint and dummy credentials. The AWS profile uses the regional managed endpoint and SDK default credential chain (local AWS credentials or EC2 IAM role); never commit credentials. Provision cloud tables explicitly. The same artifact can run locally or on EC2. Startup must fail on unknown strategy; use the transactional strategy by default once implemented. Incomplete early milestones must not claim that the final strategy is available.

### Purchase strategies

Use a PurchaseStrategy interface selected at startup through Spring Boot conditional bean configuration. The controller and PurchaseService delegate to the selected implementation.

| Stage | Strategy | Instances | Behavior to investigate |
| --- | --- | --- | --- |
| V1 | naive | 1 | Separate read, check, absolute stock update and order write. |
| V2 | local-lock | 1 | Same logic with synchronized on a shared service object. |
| V3 | local-lock | 2 | Same code, separate JVM locks, shared database. |
| V4 | conditional | 2 | Atomic decrement conditioned on stock > 0, then separate order write. |
| V5 | transactional | 2 | TransactWriteItems: conditional decrement and conditional order creation together. |

The order write must reject an existing order ID. Handle transaction cancellation reasons and transient failures with bounded retries where appropriate; distinguish technical failures from depleted stock. All four purchase strategies passed local regression tests and the eight-plan local smoke matrix; formal repetitions and managed AWS validation remain pending.

## Experiments and evidence

See the [experiment plan](experiments/README.md), [local reproduction guide](docs/reproduction.md) and [results organization](experiments/results/README.md). Smoke observations are documented below. See the [verified formal local results](experiments/results/local/formal/formal-20261212T125716Z-3fQwq4/README.md).

## Setup, costs and cleanup

**Start here:** [current end-to-end local instructions](docs/reproduction.md). The milestone sections below preserve historical implementation and validation details; their early commands and expectations are not the current setup procedure.

### Bootstrap (step 5.1)

At step 5.1, the initial application contained only the Spring Boot entry point and a context smoke test. The DynamoDB dependency was declared but no database configuration was implemented. No AWS account or Docker was needed for that milestone.

Prerequisites: Amazon Corretto 25 (or another Java 25 JDK), and network access to Maven Central on the first build. The Maven Wrapper downloads Maven 3.9.11 if needed. Its scripts are from [Apache Maven Wrapper 3.3.4](https://github.com/apache/maven-wrapper/tree/maven-wrapper-3.3.4), with license and notice included under `.mvn/wrapper/`.

From the repository root (Linux/macOS):

```bash
cd labs/black-friday-concurrency
java -version
./mvnw --version
./mvnw clean verify
./mvnw spring-boot:run
```

On Windows, use `mvnw.cmd` instead of `./mvnw`. Expected: the context test passes, the executable JAR is built, and the embedded server starts on port 8080. No endpoint exists yet; an HTTP 404 at the root is expected. Stop the server with Ctrl+C. The build and server startup were verified locally on 2026-12-08. The HTTP 404 response was not explicitly tested.

#### Bootstrap validation

- Environment: local Linux x86_64, Amazon Corretto 25.0.5.1 (SDKMAN candidate `25.0.5.1.2-amzn`), Spring Boot 4.0.10, configured Maven 3.9.11 and AWS SDK BOM 2.59.16.
- Tested commit: [`3ec278e`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/3ec278e44382696c0196953a75c20b5c21618225).
- `./mvnw clean verify`: BUILD SUCCESS; executable JAR generated (2026-12-08 10:47:10 UTC-03:00).
- `cat target/surefire-reports/*.txt`: 1 test, 0 failures, 0 errors, 0 skipped (`BlackFridayConcurrencyApplicationTests`).
- `./mvnw spring-boot:run`: embedded Tomcat 11.0.27 started on HTTP port 8080 (2026-12-08 10:49:45 UTC-03:00).

Evidence source: local terminal output supplied by the maintainer. No AWS resources or purchase experiments were exercised. These are bootstrap checks, not experimental results.

### DynamoDB setup (step 5.2)

Status: local setup and integration verified on 2026-12-08; managed AWS validation pending.

Requirements: Java 25, Docker Engine with Docker Compose v2, and access to Docker Hub and Maven Central for the first run. The local database uses the pinned image `amazon/dynamodb-local:3.3.1`, shared database mode and in-memory storage. Port 8000 is bound to loopback only. The administration container uses `amazon/aws-cli:2.31.0`; no host AWS CLI installation or AWS account is required. Both pinned images were pulled successfully during local validation.

From the lab directory:

```bash
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

The administrative script waits for the local database, creates `Products` and `Orders` if missing, and inserts the four catalog products listed in step 5.6.1 only when their IDs do not already exist. It never overwrites inventory or deletes orders. On an existing dataset, use a fresh database for the integration test: the test expects the initial product with stock 1. Do not run the test concurrently with purchase experiments.

Expected on a fresh database: the context test and local integration test pass, both tables have the expected string partition keys, the seeded product is readable, and a uniquely identified temporary order can be written, read and deleted. These expected outcomes were confirmed by the local integration test on 2026-12-08.

#### Local integration validation

- Environment: Linux x86_64, Amazon Corretto 25.0.5.1, Spring Boot 4.0.10, Maven 3.9.11, Docker 29.6.2 and Docker Compose v2.34.0-desktop.1; pinned DynamoDB Local and AWS CLI image tags as above.
- Tested implementation: [`dc5e936`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/dc5e936a05b208297eee7f1c4dd6de0ce29d27e1).
- `docker compose up -d dynamodb-local`: image pulled and container started.
- `docker compose run --rm -T --no-deps aws-cli`: image pulled, both tables created, seed product read back with stock 1.
- `RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify`: BUILD SUCCESS at 2026-12-08 11:18:21 UTC-03:00; 2 tests, 0 failures, 0 errors, 0 skipped. Both context and local integration tests passed; executable JAR generated.
- The Maven/Guice deprecated Unsafe and Mockito/Byte Buddy dynamic-agent warnings were non-blocking. Future JDK compatibility may require attention.

Evidence: maintainer-supplied terminal output. This is infrastructure integration validation, not a purchase experiment. Managed AWS, standalone startup after this change, repeat initialization, cleanup and the non-opt-in build were not separately exercised in this run.

Without the opt-in environment variable, the integration test is skipped and the normal context test requires no running database:

```bash
./mvnw clean verify
```

The `local` Spring profile is the default and explicitly connects to `http://127.0.0.1:8000` with synthetic credentials and region `us-east-1`. The AWS profile uses the SDK's default credentials and region chains. Select exactly one environment profile. The client is created at startup, but no database request or table creation is triggered by normal application startup. All four purchase strategies, REST API and storefront are implemented.

```bash
./mvnw spring-boot:run
```

The same local endpoint can be used by independent JVMs on the host. Local cleanup (stop any application processes first):

```bash
docker compose down
```

**This deletes the entire in-memory local lab dataset.** Re-run setup to start with a fresh dataset. Save any experimental evidence before cleanup. Images remain cached and may be removed manually if desired. No AWS resources are created by these local commands.

#### Managed AWS (not yet validated)

The `aws` profile is explicitly opt-in. It does not create tables or modify infrastructure on startup. This historical bootstrap configuration used fixed table names; the managed application configuration now requires explicit lab-scoped names and opt-in. See [managed application configuration](docs/aws-application.md). Do not use an existing production dataset, set custom SDK endpoint overrides or share credentials. Managed provisioning commands and the actual cost estimate will be documented before the cloud execution milestone. No managed AWS resources have been created or tested.

References: [DynamoDB Local setup](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/DynamoDBLocal.DownloadingAndRunning.html), [SDK endpoint configuration](https://docs.aws.amazon.com/sdk-for-java/latest/developer-guide/endpoint-config.html), [SDK credential chain](https://docs.aws.amazon.com/sdk-for-java/latest/developer-guide/credentials-chain.html), [SDK region chain](https://docs.aws.amazon.com/sdk-for-java/latest/developer-guide/region-selection.html), [AWS CLI Docker images](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-docker.html).

### Persistence layer (step 5.3)

The persistence layer uses immutable Java records (`Product` and `Order`) and two concrete Spring repositories with constructor injection and the direct DynamoDB SDK client. The repositories handle item mapping and persistence, not purchase business rules.

- `ProductRepository.findById`: strongly consistent read; returns an empty Optional if missing.
- `ProductRepository.updateStock`: sets an absolute stock value and rejects missing products. Intentionally does not prevent concurrent read-modify-write races; this is the baseline operation for the naive strategy, not a safe purchase algorithm.
- `OrderRepository.save`: conditional Put rejects existing order IDs.
- `OrderRepository.findAll`: paginated Scan with consistent reads; no ordering guarantee and no atomic snapshot across pages. Suitable for the small lab dataset when requests have settled.

With the database and tables prepared as above, run:

```bash
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

Seven new repository tests exercise existing/missing products, stock updates, rejection of updates to missing products, order persistence, duplicate rejection and order listing. Each test uses unique synthetic IDs and removes its own records afterward. The main seed product is not modified by repository tests. The order repository tests exercise persistence independently of purchase rules, so their synthetic product IDs need not exist in Products. Do not run tests concurrently with experiments. Expected total: 9 tests, no failures, errors or skips. This result was confirmed locally on 2026-12-08.

#### Persistence validation

- Tested implementation: [`d171cf5`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/d171cf593161f3e8406ace74b8d41144958d3654).
- Environment: local Linux with the previously validated Java 25 and DynamoDB Local setup.
- Build: BUILD SUCCESS at 2026-12-08 11:47:28 UTC-03:00; executable JAR generated.
- Surefire reports: `BlackFridayConcurrencyApplicationTests` (1), `DynamoDbLocalTests` (1), `ProductRepositoryTests` (4), `OrderRepositoryTests` (3). Total: 9 tests, 0 failures, 0 errors, 0 skipped.
- Evidence source: maintainer-supplied build and Surefire report summaries.

These checks validate repository behavior on DynamoDB Local. They do not establish concurrency correctness, managed AWS behavior, or performance.

No purchase strategies, HTTP endpoints or new AWS resources are introduced in this milestone.

### Naive purchase strategy (step 5.4)

The application now has a stable `PurchaseService` that delegates to one startup-selected `PurchaseStrategy`. At step 5.4 the only implementation was `NaivePurchaseStrategy` (V1), with an interim default of `naive`. Step 5.9 adds the final strategy and changes the default to `transactional`.

```bash
LAB_PURCHASE_STRATEGY=naive ./mvnw spring-boot:run
```

An explicit environment-variable placeholder maps `LAB_PURCHASE_STRATEGY` to the Spring property `lab.purchase-strategy`. An unsupported value leaves no strategy bean and prevents application startup. The configuration is not a runtime switch.

The baseline reads a product, rejects missing products and exhausted stock, writes the absolute stock value minus one, creates a unique order with a UTC timestamp, persists it and returns the confirmed order. These operations deliberately remain separate: concurrent requests can observe the same stock, and an order-write failure can leave stock reduced. No sleeps, barriers or synchronization are included in production execution.

With DynamoDB Local running and the tables prepared, execute:

```bash
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

Four new integration tests exercise a successful purchase, exhausted stock, a missing product and two sequential purchases of the last unit. They use isolated synthetic product IDs and remove their own products and orders. Expected total: 13 tests, no failures, errors or skips. This result was confirmed by the local Surefire reports supplied by the maintainer on 2026-12-08.

#### Naive purchase validation

- Tested implementation: [`ba3bbb5`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/ba3bbb57b026e8a06fd50702d08b561cc68d6640).
- Environment: previously prepared local Java 25 / DynamoDB Local lab.
- Surefire reports: application context (1), DynamoDB Local integration (1), product repository (4), order repository (3), naive purchase strategy (4). Total: 13 tests, 0 failures, 0 errors, 0 skipped.
- Evidence: maintainer-supplied Surefire summaries. The final Maven build status was not included in this excerpt; rejection of unsupported strategy configuration was not independently exercised.

These sequential tests do not establish concurrency correctness; the race is a hypothesis to reproduce in the controlled experiments.

No HTTP endpoints, UI, additional strategies or managed AWS resources are introduced by this milestone.

### REST API (step 5.5)

Two controllers expose the three agreed endpoints. ProductService and OrderService handle queries; PurchaseService continues to delegate to the selected strategy. Product and Order records are returned directly because their fields match the API contract. PurchaseRequest validates a non-blank product ID; ApiError provides a code and message.

| HTTP status | Error code |
| --- | --- |
| 400 | INVALID_REQUEST |
| 404 | PRODUCT_NOT_FOUND |
| 409 | OUT_OF_STOCK |
| 500 | INTERNAL_ERROR |
| 503 | SERVICE_UNAVAILABLE |

The API maps known transient SDK service failures (throttling, HTTP 429/5xx), SDK timeouts and direct I/O causes to 503; other SDK failures remain technical errors (500), not inventory rejections. Future strategies must classify transaction cancellation reasons before returning domain errors. Internal error details are logged but not returned to clients. No automatic purchase retry or HTTP idempotency is added.

The local profile binds the HTTP server to 127.0.0.1 to prevent unintended network exposure. Keep deliberately unsafe strategies private in AWS.

With the local database running and prepared, execute:

```bash
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

Expected: 25 tests (13 previous, 9 MVC integration tests backed by DynamoDB Local and 3 standalone MVC error tests using mocked service failures), no failures, errors or skips. The API integration tests use isolated product IDs and clean up their records. Do not run these tests concurrently with experiments. Error tests exercise HTTP mapping, not actual AWS outages. All 25 tests passed in the local Surefire reports supplied by the maintainer on 2026-12-08.

#### REST API validation

- Tested implementation: [`bb44a03`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/bb44a0367134938e0bd1b50e2b2081798ce80ab2).
- Environment: previously prepared local Java 25 / DynamoDB Local lab.
- Surefire reports: application context (1), DynamoDB Local (1), product repository (4), order repository (3), naive purchase strategy (4), PurchaseApiTests (9), ApiErrorTests (3). Total: 25 tests, 0 failures, 0 errors, 0 skipped.
- Evidence: maintainer-supplied Surefire report summaries. Final Maven build status was not included in the excerpt. Manual HTTP checks, actual AWS outages, and controlled concurrent purchase experiments were not exercised.

Manual read-only checks (start the app with `./mvnw spring-boot:run` first):

```bash
curl -i http://127.0.0.1:8080/api/products/headphone-001
curl -i http://127.0.0.1:8080/api/orders
```

A manual purchase changes the seed inventory and creates an order. Use a dedicated fresh dataset and reset the local database before running tests that require stock 1. The UI, controlled concurrency experiments and managed AWS verification remain pending.

### Catalog expansion (step 5.6.1)

Approved scope extension: a four-product storefront for a more realistic shopping experience. The original experiment still targets headphone-001. The Products and Orders schemas, purchase strategies and all existing endpoints are unchanged.

| Product ID | Name | Initial stock (fresh seed only) |
| --- | --- | ---: |
| headphone-001 | Headphones | 1 |
| smartwatch-001 | Smartwatch | 15 |
| keyboard-001 | Mechanical Keyboard | 20 |
| mouse-001 | Wireless Mouse | 30 |

The local administration script seeds missing products with conditional PutItem operations. Re-running setup preserves existing products, stock and orders; it is not an experiment reset. Names and stock come from DynamoDB. Future frontend assets may provide illustrative prices, descriptions and photos; they are not business data or payment amounts.

GET /api/products returns the product records (including sold-out products) using a paginated, strongly consistent Scan. Results have no guaranteed order and are not a cross-item atomic snapshot; the frontend can choose its own presentation order. Scan is appropriate for this small dedicated lab, not a production catalog recommendation.

From the lab directory, keep the local database running and re-run the seed script before testing:

```bash
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

Expected: 28 tests, no failures, errors or skips (25 previous plus 1 repository and 2 API tests). New tests check listing multiple products including a sold-out item, current stock in API output, and presence of all four catalog IDs. Seed presence assertions do not require untouched stock for the three additional products. The earlier infrastructure test still requires headphone-001 at stock 1. All 28 tests passed in the local Surefire summaries supplied by the maintainer on 2026-12-08.

#### Catalog validation

- Tested implementation: [`fed7afc`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/fed7afc0df2afd9f1bc718209e5230c40f973329).
- Environment: previously prepared local Java 25 / DynamoDB Local lab.
- Surefire reports: application context (1), DynamoDB Local integration (1), product repository (5), order repository (3), naive purchase strategy (4), PurchaseApiTests (11), ApiErrorTests (3). Total: 28 tests, 0 failures, 0 errors, 0 skipped.
- The API tests confirm the four seeded IDs are present and listing includes current stock and sold-out items.
- Evidence: maintainer-supplied Surefire report summaries. Final Maven build status, seed command output and repeat-initialization behavior were not included in the supplied excerpt. No managed AWS execution or controlled concurrency experiments were performed.

The experiment plan remains unchanged: use a dedicated clean dataset, capture the tested product's initial stock and order IDs, and count only new orders for that product. No storefront assets, payments, cart, new dependencies or managed AWS resources are introduced in this step.

### DROP storefront (steps 5.6.2–5.6.4)

The approved DROP V4.1 design is served by Spring Boot from static resources. A small hash-based navigation layer preserves the preview's shop, product, orders and experiment views without a frontend framework. CSS, JavaScript modules and WebP assets are local. No CDN, package manager or additional runtime dependencies are required.

The browser calls the existing products and orders API on the same origin. Catalog metadata supplies commercial display names, descriptions, illustrative USD prices and images; stock comes from DynamoDB. The order page lists all persisted lab orders (no authentication). Product illustrations are AI-generated fictional products, not actual manufacturer photography. See the image README.

GET /api/lab/info exposes only the configured strategy on the responding server. It does not change strategy or expose credentials. The monitor captures initial stock and existing order IDs before a run, then compares the selected product's stock and new orders after an explicit evaluation. Both actions require a quiescent dedicated dataset. Separate reads are not atomic; no consistency verdict is shown automatically during a run. Baselines are held in the current tab until reload. Missing baseline order IDs invalidate the comparison. No resets, fake orders, simulated overselling or automatic purchase retries exist in the actual UI.

A purchase is confirmed only after the API returns success. The UI blocks duplicate in-flight submissions within a tab, not across independent clients. Network and technical failures can have unknown outcomes; refresh and inspect persisted data before attempting again.

From the lab directory, with the local database prepared:

```bash
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
./mvnw spring-boot:run
```

Expected total: 31 tests (28 previous + 3 storefront tests covering HTML, static assets and strategy metadata). All 31 passed locally on 2026-12-09. Open http://127.0.0.1:8080 in a browser. Verify all four product views, purchase confirmation, sold-out state, shared orders, monitor baseline/evaluation and refresh. Run automated tests before manual purchases: the existing infrastructure test requires headphone-001 at stock 1. For a clean local dataset after manual tests, stop the app, save evidence if needed, and use docker compose down followed by the normal setup commands. This destroys the dedicated in-memory local dataset.

#### V4.1 design refinement

The maintainer approved a borderless, warm product card layout on a neutral page background, a compact centered navigation header, a contextual promotional strip and a cropped headphone image without the original top/bottom bands. The Orders link toggles the shared order list and returns to the previous route and scroll position after reloading live data. Direct entry to the Orders route falls back to the shop when closed. The API, strategy and experiment logic remain unchanged. The approved standalone preview used simulated data; only its presentation and navigation refinements were ported. The live implementation requires post-refinement validation; the prior 31-test result below applies to the earlier V3 commit.

#### Storefront automated validation

- Tested implementation: [`e0207ad`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/e0207ada02808017bd3a0ebf012ed6f616a73f27).
- Local environment: Linux, Java 25 and DynamoDB Local. The first build attempt failed because the active JDK did not support release 25. After selecting Java 25, integration tests initially failed with connection refused at 127.0.0.1:8000; the API returned 503 in affected requests. The local database was subsequently made available and the build repeated successfully, without implementation changes.
- `RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify`: BUILD SUCCESS at 2026-12-09 22:12:55 UTC-03:00; 31 tests, 0 failures, 0 errors, 0 skipped; total 4.774 s; executable JAR generated and repackaged.
- Evidence: maintainer-supplied terminal excerpts. Automated tests establish static resource availability and API behavior, not execution of browser JavaScript or end-to-end UI behavior. The latter remains pending.

The frontend does not establish concurrency correctness. Controlled experiments, browser validation of the real integration, and managed AWS validation remain pending.

### Local lock strategy (step 5.7)

V2 and V3 use the same `LocalLockPurchaseStrategy` singleton Spring bean. The entire read/check/update/order-write operation is protected by a synchronized instance method. This deliberately serializes all purchases handled by that bean, even for different products. The naive strategy and its default startup configuration remain unchanged. The separate stock and order writes are still not atomic, and other writers or independent application instances are not protected by the monitor.

Six new local integration tests exercise successful purchase, exhausted stock, missing product, sequential last-unit purchase, two concurrent callers for one unit, and twelve callers for three units. The tests use independent synthetic products and clean up their own orders. A start latch outside the synchronized method coordinates callers; bounded waits prevent indefinite blocking. Unexpected technical exceptions fail the test, rather than being counted as stock rejections. These are regression tests, not recorded EXP02/EXP03 measurements.

Expected total: 37 tests (31 previous + 6 local-lock tests), no failures, errors or skips.

```bash
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

Use a fresh dedicated local dataset if headphone-001 was already purchased during manual UI validation. Stop both application instances before resetting the in-memory database; docker compose down destroys its contents. Preserve any needed evidence first.

After a successful build, open two terminals in the lab directory with Java 25 active and start the same executable JAR on different ports:

```bash
# Terminal A (V2 alone, or first instance of V3)
LAB_PURCHASE_STRATEGY=local-lock java -jar target/black-friday-concurrency-0.0.1-SNAPSHOT.jar --server.port=8080
```

```bash
# Terminal B (only for V3)
LAB_PURCHASE_STRATEGY=local-lock java -jar target/black-friday-concurrency-0.0.1-SNAPSHOT.jar --server.port=8081
```

Both use the same DynamoDB Local at 127.0.0.1:8000 through the default local profile. Check the strategy on each server:

```bash
curl -fsS http://127.0.0.1:8080/api/lab/info
curl -fsS http://127.0.0.1:8081/api/lab/info
```

Each should return {"strategy":"local-lock"}. Open either storefront to observe shared inventory and orders. Simply opening two instances or submitting two requests together does not establish deterministic overselling. EXP03 requires independent JVMs and controlled interleaving; its execution harness and measurements remain pending.

#### Local lock validation

- Tested implementation: [`8473283`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/84732832194d83fd48251c34db12d07a6c308b1d).
- Maintainer-supplied Surefire summaries: application context (1), API errors (3), purchase API (11), storefront (3), DynamoDB Local (1), order repository (3), product repository (5), local-lock strategy (6), naive strategy (4). Total: 37 tests, 0 failures, 0 errors, 0 skipped.
- The six local-lock tests passed, including the one-JVM concurrent last-unit and multi-unit cases.
- The initial JAR startup failed because Java 21 was active (class file version 65) while the artifact requires Java 25 (69). After correcting the runtime environment, both localhost:8080 and localhost:8081 returned {"strategy":"local-lock"} at /api/lab/info.
- Evidence consists of terminal excerpts from the maintainer. The final Maven BUILD SUCCESS line and full process logs were not supplied. The HTTP responses confirm strategy selection, not a controlled cross-JVM race or atomicity between stock and order writes.
- Formal experiment measurements and managed AWS validation remain pending.

#### Storefront merge record

PR #12 was merged after the maintainer approved V4.1. The supplied 31-test build result was for the earlier V3 implementation. No post-refinement automated report or complete manual UI checklist was supplied, so those results are not assumed. The subsequent 37-test suite passed on the local-lock branch, including the existing storefront resource tests; full manual browser validation remains undocumented.

### Conditional write strategy (step 5.8)

V4 uses `LAB_PURCHASE_STRATEGY=conditional`. The repository issues a single UpdateItem with:

- ConditionExpression: `attribute_exists(productId) AND #stock > :zero`
- UpdateExpression: `SET #stock = #stock - :one`

DynamoDB applies the condition and decrement atomically against the current item. No read-modify-write cycle or JVM lock is required. The missing-product guard prevents accidental upsert. On conditional failure, ALL_OLD returns the item at rejection; the repository distinguishes missing product (404), exhausted stock (409), and malformed state (technical failure). See [AWS UpdateItem API](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_UpdateItem.html) and [concurrent update best practices](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/BestPractices_ImplementingVersionControl.html).

The order is constructed before decrement and saved afterward as a separate conditional PutItem. OrderFactory generates a UUID and timestamp; tests can inject an alternative factory to force a real duplicate ID without exposing a test endpoint. If order creation fails after decrement, the stock is not rolled back. There is no application retry or compensating write. The decrement is not idempotent: SDK retries after ambiguous transport/service failures can consume additional units without additional orders; this limitation must not be confused with overselling. HTTP idempotency remains out of scope. The expected contention outcomes assume no such unresolved technical failure.

Ten new integration tests (three repository tests, seven strategy tests) cover successful decrement, depleted/missing stock, sequential purchases, simultaneous attempts against separate strategy/repository objects sharing DynamoDB Local, and a real duplicate-ID PutItem rejection. The failure test verifies that stock decreases from one to zero while the pre-existing order remains unchanged and no new order is persisted. Separate objects in one JVM are not a two-JVM experiment.

Expected suite: 47 tests (37 previous + 10), zero failures, errors or skips. Stop both previous app instances before building. With Java 25 active and the dedicated local database prepared, run:

```bash
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

Run the new artifact using `LAB_PURCHASE_STRATEGY=conditional` on ports 8080 and 8081 as in step 5.7. Formal EXP04a/EXP04b runs and managed AWS validation remain pending.

#### Conditional strategy validation

- Tested implementation: [`26d7929`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/26d7929f85f805ac5b53688fcfbd6d915ef3b2df).
- Maintainer-supplied Surefire summaries: application context (1), API errors (3), purchase API (11), storefront (3), DynamoDB Local (1), order repository (3), product repository (8), conditional strategy (7), local-lock strategy (6), naive strategy (4). Total: 47 tests, 0 failures, 0 errors, 0 skipped.
- All ten new tests passed, including concurrent callers using independent strategy objects and the real duplicate-order conditional PutItem rejection. In the latter test the inventory decreased from one to zero, the existing order remained unchanged, and no new order was persisted.
- PR #14 was already merged when the evidence was received. This record is carried forward into the next implementation branch.
- The final Maven build status line and a standalone conditional JAR endpoint response were not supplied. The Spring integration tests exercise the conditional strategy; formal cross-JVM experiment measurements and managed AWS validation remain pending.

### Transactional write strategy (step 5.9)

V5 uses a single TransactWriteItems request in PurchaseTransactionRepository, with a conditional stock decrement (Products) followed by a conditional order Put (Orders). DynamoDB commits both or neither. The existing OrderFactory creates one identity and timestamp per logical purchase; the strategy returns the order only after successful transaction completion. No Spring @Transactional annotation or Java lock is required. All four strategies remain selectable; the application now defaults to transactional as planned.

A fresh UUID client request token is generated once per logical purchase and the exact immutable transaction request is reused for retries. AWS documents a ten-minute idempotency window for identical requests with the same token. This is not HTTP request idempotency: submitting a fresh purchase generates a new order and token. See [TransactWriteItems API](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_TransactWriteItems.html) and [transaction behavior](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html).

Cancellation reasons are ordered by operation. Only a product condition failure with no other failing operation becomes 404 (missing product) or 409 (depleted stock), based on ALL_OLD at rejection. An order-ID conflict or unexpected/mixed cancellation remains technical. Explicitly transient transaction cancellations (conflict, throughput or throttling) get at most three application-level attempts with short randomized backoff; the SDK may also retry internally. Exhausted contention and unresolved in-progress outcomes map to 503, never to out of stock. No blind retry of unknown failures, no compensating write, no claim of exactly-once HTTP purchases. The conditional strategy remains unchanged, including its failure mode.

Expected total: 63 tests (47 previous + 7 transactional local integration + 7 transaction repository unit + 1 API error mapping + 1 default strategy assertion). The integration tests reuse the V4 scenarios, including independent strategy objects in one JVM and a real order-ID collision. In the collision case V5 must preserve stock at one, leave the existing order unchanged and persist no new order. Unit tests use a mocked SDK client to verify cancellation classification, bounded retries and unchanged request/token, not to establish DynamoDB service behavior.

With Java 25 active, both older JVMs stopped, no LAB_PURCHASE_STRATEGY override in the test shell, and dedicated local tables prepared:

```bash
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
java -jar target/black-friday-concurrency-0.0.1-SNAPSHOT.jar --server.port=8080
```

The default /api/lab/info response should be {"strategy":"transactional"}. Explicit LAB_PURCHASE_STRATEGY overrides still allow all previous variants. Formal EXP05a/b/c, actual cross-JVM contention, and managed-service validation remain pending. DynamoDB Local may not reproduce managed transaction conflicts; mocked retry tests are intentionally separate.

#### Transactional strategy validation

- Tested implementation: [`52fbfea`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/52fbfead9bcae943d60b0ea520a41173b671505d).
- Maintainer-supplied Surefire summaries: application context (2), API errors (4), purchase API (11), storefront (3), DynamoDB Local (1), order repository (3), product repository (8), purchase transaction repository (7), conditional strategy (7), local-lock strategy (6), naive strategy (4), transactional strategy (7). Total: 63 tests, 0 failures, 0 errors, 0 skipped.
- All seven transactional integration tests passed, including concurrent purchases and the real duplicate-order rejection: stock remained one, the existing order remained unchanged, and no new order was persisted. The seven mock-client tests also passed, covering request/token reuse, retry limits and cancellation classification.
- The running JAR returned {"strategy":"transactional"} from localhost:8080/api/lab/info. The active runtime initially remained Java 21 despite SDKMAN setting JAVA_HOME to Java 25, because an earlier PATH entry selected Java 21. The maintainer corrected the shell configuration and confirmed Amazon Corretto 25 in a clean shell.
- Evidence: maintainer-supplied terminal excerpts. The final Maven BUILD SUCCESS line was not supplied. These are regression tests and startup checks, not formal experiment measurements or managed-service validation.

### Experiment data preparation (step 5.10.1)

The local-only `experiment-data` Compose tool prepares the dedicated `headphone-001` dataset without dropping tables or resetting other catalog products. It uses the existing pinned AWS CLI image, dummy credentials and fixed internal DynamoDB Local endpoint. It is not an HTTP endpoint and does not accept a managed AWS endpoint.

Stop **all** application instances and test/workload processes before resetting or taking a baseline. Preserve any needed evidence first. The tool deletes all existing orders belonging to headphone-001 and sets only that product's stock. It does not change other product attributes, other products or their orders. Reset is not atomic: if interrupted, keep writers stopped and run the same preparation again. A missing seed product or unsupported order ID causes refusal before deletion; conditional deletes prevent removal of an order whose product no longer matches.

From the lab directory:

```bash
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
docker compose run --rm -T --no-deps experiment-data inspect
docker compose run --rm -T --no-deps experiment-data A --confirm-reset
docker compose run --rm -T --no-deps experiment-data B --confirm-reset
docker compose run --rm -T --no-deps experiment-data C --confirm-reset
docker compose run --rm -T --no-deps experiment-data A --confirm-reset
```

| Scenario | Stock | Existing orders for headphone-001 |
| --- | ---: | --- |
| A | 1 | 0 |
| B | 10 | 0 |
| C | 1 | 1 (experiment-collision-headphone-001) |

C seeds a deterministic existing order with timestamp 2026-01-01T00:00:00Z. Its ID must be reused only by the upcoming test-only collision fixture. The existing order belongs to the baseline, not the new orders. Preparing C does not itself trigger a purchase or a failure. A later A/B reset removes that fixture. The normal aws-cli initialization still preserves existing inventory and orders.

The tool scans all pages with consistent reads, verifies the prepared stock and order IDs, and prints the product and target order records. Use inspect for read-only checks while writers are idle. Preparation output is not experiment evidence until a workload has run and final state is collected. Expected final state after the sample commands is A (stock one, no target orders), suitable for the existing 63-test suite.

#### Experiment data preparation validation

- Tested implementation: [`cd64810`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/cd64810293344fc61d845433dcc008eb11212573).
- Maintainer-supplied terminal output confirmed read-only inspection (stock 1, no orders) and sequential preparation A (1/0), B (10/0), C (1/1), A (1/0). Scenario C returned the exact reserved order ID, product ID and timestamp; returning to A removed it.
- Full Maven regression: 63 tests, 0 failures, 0 errors, 0 skipped, BUILD SUCCESS; total 7.843 s, completed 2026-12-10T21:02:18-03:00. Runtime Java 25.0.5.1, Spring Boot 4.0.10, local profile. Executable JAR was repackaged successfully.
- No before/after comparison of other products and their orders was supplied. Preservation is enforced by the scoped script operations but has not been independently demonstrated in a dedicated runtime check. No formal workload or managed AWS measurement was made.
- PR #16 was already merged when the final evidence was received; the evidence is carried into the next implementation branch.

Managed AWS preparation, concurrency workload, deterministic coordination and result collection remain subsequent work.

### Concurrent HTTP workload (step 5.10.2)

The test-side ConcurrentPurchaseRunner uses Java 25 HttpClient and one virtual thread per attempt (1–100 attempts). It waits for every caller at a start gate, then releases them together and assigns ports round-robin across one or two independent loopback servers. Each server must report the requested strategy at /api/lab/info before any purchase is dispatched. The runner targets only headphone-001 on 127.0.0.1, with no proxy, redirects or application-level HTTP retries. No new dependency or runtime endpoint is required.

The manual entry point ConcurrentPurchaseRun is intentionally outside the default Surefire naming patterns and requires explicit confirmation. The normal regression suite does not execute it. Eight automated runner tests use classification checks and temporary loopback HTTP servers; they do not touch the lab database. Expected default suite: 71 tests (63 previous + 8 new).

For a smoke test, stop all writers, prepare A, run the normal suite, then start two JVMs with the same transactional strategy:

```bash
docker compose run --rm -T --no-deps experiment-data A --confirm-reset
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

Terminal 1:

```bash
LAB_PURCHASE_STRATEGY=transactional java -jar target/black-friday-concurrency-0.0.1-SNAPSHOT.jar --server.port=8080
```

Terminal 2 (Java 25 also required):

```bash
LAB_PURCHASE_STRATEGY=transactional java -jar target/black-friday-concurrency-0.0.1-SNAPSHOT.jar --server.port=8081
```

Terminal 3:

```bash
./mvnw -Dtest=ConcurrentPurchaseRun -Dlab.runner.confirm=true \
  -Dlab.runner.strategy=transactional -Dlab.runner.attempts=2 \
  -Dlab.runner.ports=8080,8081 \
  -Djdk.httpclient.enableAllMethodRetry=false -Djdk.httpclient.disableRetryConnect=true test
```

Expect two client attempts, normally one HTTP 201 with an order ID and one HTTP 409 with code OUT_OF_STOCK. The runner counts only valid 201 responses for the target product as confirmations and only explicit 409 OUT_OF_STOCK as stock rejections. Other HTTP results and I/O failures are technical failures. Each attempt prints its assigned port, status, outcome and order ID if confirmed. A technical failure does not prove no order was persisted. The JDK retry flags disable all-method retries and connection retry behavior for the manual run (see [JDK HTTP client properties](https://docs.oracle.com/en/java/javase/25/docs/api/java.net.http/module-summary.html)); there is no exactly-once HTTP guarantee.

Preflight has a ten-second full-response wait per server, connect timeout three seconds, request timeout fifteen seconds, readiness timeout ten seconds and a common thirty-second workload deadline. An incomplete workload or unexpected worker exception aborts the manual run, rather than inventing missing outcomes; cancellation does not guarantee server-side termination. Stop writers and wait for quiescence before inspecting/resetting. If a technical result or aborted run occurs, reconcile persisted data before another run.

After the smoke test, stop both JVMs and inspect with `docker compose run --rm -T --no-deps experiment-data inspect`. Expected stock 0, one new order if both calls completed normally. Restore A before further regression testing. These are smoke checks of the runner, not formal EXP05a repetitions. The start gate does not enforce the read/write interleaving needed for EXP01/EXP03. Scenario C injection and persisted-state evidence/CSV are subsequent steps. Managed endpoints are not supported by this initial runner.

#### Concurrent HTTP runner validation

- Tested implementation: [`0752832`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/0752832c515fd896a73607d8b98a144eaf01d691).
- Maintainer-supplied Surefire reports: 71 automated tests (63 prior + 8 runner tests), 0 failures, 0 errors, 0 skipped. The separately selected manual ConcurrentPurchaseRun also passed (1 test, 0 failures/errors/skips, BUILD SUCCESS).
- Manual local transactional smoke workload started at 2026-12-11T01:16:32.773450067Z (2026-12-10 22:16:32 Recife). Two attempts were sent to ports 8080 and 8081; port 8080 returned HTTP 409 OUT_OF_STOCK, port 8081 returned HTTP 201 CONFIRMED. Summary: 2 attempted, 1 confirmed, 1 stock rejection, 0 technical failures.
- Post-workload consistent database inspection returned stock 0 and exactly one order for headphone-001. The persisted order ID (1976ae16-3669-472d-b25a-c0b3ebf2f94a) exactly matched the HTTP confirmation; createdAt was 2026-12-11T01:16:32.834562818Z. The expected scenario A baseline is stock 1 and no orders; a separate immediately preceding baseline snapshot was not supplied for this workload.
- Manual Maven execution completed at 2026-12-10T22:16:33-03:00 (total build time 1.969 s). The Guice Unsafe deprecation warning did not prevent success. Automated reports were supplied separately; the automated build's final Maven status line was not included.
- PR #17 was already merged when the final evidence arrived; this record is carried into the next branch. This is a smoke test, not a formal EXP05a repetition, a deterministic read/write interleaving, or a managed DynamoDB measurement.

### Controlled interleaving and collision fixtures (step 5.10.3)

ControlledInterleavingRun starts the real Spring application in one or two independent child JVMs using the Surefire test classpath. The normal executable JAR and production source are unchanged. The child uses the local profile and loopback binding, with explicit test-only primary beans. It prints its PID and port after startup; logs remain under target/controlled-*. The parent shuts down the children before final consistent database inspection.

For EXP01 and EXP03, the primary ProductRepository fixture intercepts updateStock immediately before the real write. Both unmodified strategies have already performed their consistent read and availability check. Their absolute write argument zero establishes that each observed stock one. A one-shot external loopback TCP barrier checks both arrivals, their expected server ports and observed stock before releasing both real writes. It does not fabricate reads, modify stock values or inject an artificial purchase success. Invalid arrivals do not release writers; timeouts or partial network release invalidate the run. EXP02 uses the ordinary concurrent runner: a barrier inside the same JVM's synchronized method would prevent the second caller from reaching it.

For EXP04b and EXP05c, a test-only primary OrderFactory returns the existing collision ID with a different timestamp. The real conditional Put or transaction rejects the duplicate. The harness checks HTTP 500 INTERNAL_ERROR, the SDK rejection class in the child log, final stock and the unchanged original order. No mocked database or synthetic rollback.

Five automated tests cover same/distinct-port barrier release, invalid arrivals and controlled plans. Expected default suite: 76 tests (71 prior + 5). The manual entry point is outside default Surefire discovery and requires explicit confirmation. Use Java 25, local DynamoDB running and **all other writers and application instances stopped**. Preserve evidence before resetting.

```bash
docker compose run --rm -T --no-deps experiment-data A --confirm-reset
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
```

For the four initial controlled smoke validations:

```bash
for experiment in EXP01 EXP03 EXP04b EXP05c; do
  case "$experiment" in
    EXP01|EXP03) scenario=A ;;
    *) scenario=C ;;
  esac
  docker compose run --rm -T --no-deps experiment-data "$scenario" --confirm-reset || break
  ./mvnw -Dtest=ControlledInterleavingRun -Dlab.controlled.confirm=true \
    -Dlab.controlled.experiment="$experiment" \
    -Djdk.httpclient.enableAllMethodRetry=false -Djdk.httpclient.disableRetryConnect=true test || break
done
```

| Experiment | Child JVMs | Fixture | Expected stock | Expected new orders | Expected HTTP |
| --- | ---: | --- | ---: | ---: | --- |
| EXP01 | 1 | Read barrier | 0 | 2 | 2 x 201 |
| EXP03 | 2 | Read barrier | 0 | 2 | 2 x 201 |
| EXP04b | 1 | Collision | 0 | 0 | 1 x 500 |
| EXP05c | 1 | Collision | 1 | 0 | 1 x 500 |

The harness verifies the exact initial stock and baseline order list, prints BASELINE, CONTROLLED_READY (one per child), READ_BARRIER (where applicable), HTTP outcomes, FINAL, PERSISTED and CONTROLLED_RESULT on success. Confirmed order IDs must match new persisted IDs in barrier runs. The collision baseline does not count as a new order. Stop on any failure and reconcile the database before resetting; never start another run with uncertain child termination. Restore A before later regression testing.

Child startup waits up to 45 seconds per JVM; socket and workload waits are bounded. Forced termination fails the run. These are smoke validations, not three formal repetitions or a benchmark. The instrumentation is absent from the production JAR and local-only. Structured evidence/CSV, complete matrix automation and managed validation remain subsequent work.

#### Controlled reproduction validation

- Tested implementation: [`00a811b`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/00a811b7189f03a9d13898f7146b70a526b69f42).
- Full regression: 76 tests, zero failures, errors or skips, BUILD SUCCESS; executable JAR repackaged successfully. Maven total time 8.420 s, completed 2026-12-10T22:32:20-03:00.
- All four explicitly selected smoke runs passed (one JUnit test each, BUILD SUCCESS). Baselines were independently read before starting child JVMs. Results below are actual local smoke observations, not the formal three-repetition dataset.

| Experiment | Start UTC | JVM PID(s) / port(s) | Initial stock | Baseline orders | Attempts | HTTP 201 | HTTP 409 | HTTP 500 | Final stock | New orders | Oversold units | Inventory balance |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| EXP01 | 2026-12-11T01:33:11.667219086Z | 1748095 / 8080 | 1 | 0 | 2 | 2 | 0 | 0 | 0 | 2 | 1 | violated |
| EXP03 | 2026-12-11T01:33:25.165618297Z | 1749081 / 8080; 1749226 / 8081 | 1 | 0 | 2 | 2 | 0 | 0 | 0 | 2 | 1 | violated |
| EXP04b | 2026-12-11T01:33:38.482108642Z | 1750218 / 8080 | 1 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | violated |
| EXP05c | 2026-12-11T01:33:49.937031687Z | 1751796 / 8080 | 1 | 1 | 1 | 0 | 0 | 1 | 1 | 0 | 0 | preserved |

- EXP01 barrier recorded two arrivals on port 8080, both observing stock 1. HTTP 201 order IDs matched persisted IDs: 822d01f6-1fbe-494f-86bf-0f15d0cc3ded and d8f8a229-4294-4f39-abb5-dbdba90bbe15.
- EXP03 barrier recorded port 8081 and port 8080, both observing stock 1, before either write. HTTP 201 order IDs matched persisted IDs: 9d1b5c37-04b2-404b-9d2a-cb5aa389de21 and b303fe86-781e-4967-a640-dfbea5d78087.
- EXP04b and EXP05c returned the expected HTTP 500 INTERNAL_ERROR (one deliberately induced technical failure per run). The reserved order experiment-collision-headphone-001 retained its original product and timestamp 2026-01-01T00:00:00Z in both runs. The passing harness also checks the corresponding SDK rejection in child logs; raw child log files were not supplied independently.
- Each run ended with CONTROLLED_RESULT verified. No unexpected technical failures were reported. Evidence consists of maintainer-provided terminal output; these runs do not establish natural race frequency, managed AWS behavior, performance or formal repeatability. The remaining matrix scenarios and formal repetitions will be collected separately.

### Structured evidence and full matrix (step 5.10.4)

The existing manual ControlledInterleavingRun now covers all eight plans. EXP02, EXP04a, EXP05a and EXP05b start the ordinary application in child JVMs without fixture beans. The other four retain the validated barrier/collision instrumentation. Independent initial and final snapshots use consistent reads while writers are stopped. Five additional automated tests cover the matrix, expected violations versus invariant checks, baseline exclusion, mismatched IDs and CSV writing. Expected regression suite: 81 tests.

With all app instances and other writers stopped, Java 25 active, Docker Compose available and a clean Linux checkout (including ss), validate:

```bash
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
docker compose run --rm -T --no-deps experiment-data A --confirm-reset
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
bash scripts/run-experiment-matrix.sh --confirm-reset 1
```

The explicit confirmation authorizes resetting only headphone-001 and its orders before every run. The script runs each of the eight plans once, labelled smoke. The three-repetition option is reserved for formal local execution after smoke validation and merge:

```bash
bash scripts/run-experiment-matrix.sh --confirm-reset 3
```

Each batch creates a new directory under target/experiment-evidence (ignored build output). Keep a copy outside target before running Maven clean. The script captures the Git commit, UTC start, runtime, configured SDK BOM and image tags, running database image ID, CLI image ID and Docker/Maven wrapper metadata. The summary contains observed HTTP counts, baseline/final stock/order counts, new orders, overselling and three independent invariants. Expected deliberately induced technical failures remain separate from stock rejections. Expected-outcome match is not equivalent to inventory consistency: the unsafe experiments can pass the hypothesis while violating invariants.

Each run directory contains summary.csv, attempts.csv, orders.csv (before/after), barrier.csv (header only for uninstrumented runs), prepare.log, run.log, child server logs and status.txt. CSV uses UTF-8 and escapes commas, quotes and line breaks. The batch summary aggregates completed runs; a divergent but completed observation is written in its own directory before assertion failure. An aborted run may lack a summary and retains the available logs; no missing result is fabricated. Stop on failure, reconcile persisted state and inspect the child processes before another reset. Do not silently rerun until results match. Batch status is COMPLETE only after all selected runs finish successfully. The CSVs are not automatically committed; review and copy sanitized evidence to experiments/results/local in the formal execution stage. Raw logs and absolute local paths must not be published unreviewed. No performance benchmark or managed AWS support.

#### Full-matrix smoke validation

- Tested implementation: [`4ee60dc`](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/4ee60dc68ea7ff5ab46fc669925b9f709a933585).
- Batch: smoke-20261211T014741Z-fsFAWG, one repetition per plan, local environment, Java runtime 25.0.5.1+2-LTS, Spring Boot 4.0.10. UTC start recorded in batch identifier; last manual build completed 2026-12-10T22:49:12-03:00.
- Maintainer-supplied terminal output includes all eight passing manual JUnit runs, eight BUILD SUCCESS markers, MATRIX_COMPLETE and the eight-row aggregate CSV.

| Experiment | JVMs | Initial stock | Baseline orders | Attempts | Confirmed | Stock rejections | Technical failures | Final stock | New orders | Oversold units | Inventory balance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| EXP01 | 1 | 1 | 0 | 2 | 2 | 0 | 0 | 0 | 2 | 1 | violated |
| EXP02 | 1 | 1 | 0 | 2 | 1 | 1 | 0 | 0 | 1 | 0 | preserved |
| EXP03 | 2 | 1 | 0 | 2 | 2 | 0 | 0 | 0 | 2 | 1 | violated |
| EXP04a | 2 | 1 | 0 | 2 | 1 | 1 | 0 | 0 | 1 | 0 | preserved |
| EXP04b | 1 | 1 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | violated |
| EXP05a | 2 | 1 | 0 | 2 | 1 | 1 | 0 | 0 | 1 | 0 | preserved |
| EXP05b | 2 | 10 | 0 | 100 | 10 | 90 | 0 | 0 | 10 | 0 | preserved |
| EXP05c | 1 | 1 | 1 | 1 | 0 | 0 | 1 | 1 | 0 | 0 | preserved |

- Totals across independent runs: 112 attempts, 17 confirmations, 93 explicit stock rejections, two expected collision-related HTTP 500 failures, zero unexpected technical failures, 12 child JVM starts. All eight rows report nonnegative stock, unchanged baseline, matching confirmed/persisted order IDs and expected-outcome match.
- EXP05b assigned 50 attempts to each port; all ten confirmations happened on port 8080 in this run. This does not establish fairness or performance differences.
- The aggregate CSV was visible in terminal output; individual CSV files, environment.txt and child logs were not separately supplied for inspection. Maintainer-supplied Surefire reports confirm 81 automated tests (76 previous + 5 ExperimentEvidenceTests), zero failures, errors or skips. The separate ControlledInterleavingRun report is the last manual execution and is excluded from the automated count. The automated build's final Maven status line was not supplied; all eight manual matrix builds reported BUILD SUCCESS. Keep this batch separate from formal repetitions; no managed AWS measurements or performance claims.

### Local lab closure (step 5.10.5)

The [reproduction guide](docs/reproduction.md) consolidates current setup, storefront use, regression tests, matrix execution, read-only evidence audit, preservation and cleanup. The independent Python standard-library auditor and seven synthetic audit tests passed validation.

Maintainer terminal output confirms seven Python audit tests passed in 0.029 s (OK) and the existing smoke batch `smoke-20261211T014741Z-fsFAWG` returned `EVIDENCE_VERIFIED phase=smoke runs=8 attempts=112 confirmed=17 out_of_stock=93 technical_failures=2`. The batch was copied outside target to a local backup directory; the copy command reported no error. The audit ran against existing files without repeating purchases. Combined with the prior 81 Java test reports, this establishes 88 passing automated tests across the two suites (not one combined build). Raw files were audited in the maintainer's environment, not independently transferred for review. No formal or managed AWS measurements are claimed.

 No application code or workload semantics changed. Review identified stale status text and the risk of losing ignored evidence during Maven clean; the guide explicitly distinguishes historical steps and requires preserving batches. Local-only evidence cannot establish managed-service behavior, natural race frequency, production correctness or performance. Local implementation acceptance was completed by PR #20; formal execution followed at the merged commit.

### Formal local execution (steps 6.1–6.2)

Formal local batch `formal-20261212T125716Z-3fQwq4` completed on 2026-12-12 at tested commit `a55298707fac9987a63c4efc6b0e1c23bd7fd2d5`: 24 runs, 336 attempts, 51 confirmations matching new persisted orders, 279 explicit stock rejections, six intentional technical failures, zero unexpected technical failures. All 24 outcomes matched the hypotheses; all final stock values were nonnegative, 18/24 runs avoided overselling and 15/24 preserved inventory balance. All nine transactional runs preserved every invariant. The maintainer's independent auditor passed; the full archive was separately reconciled with the CSVs and selected logs. Public consolidated CSVs preserve all recorded rows; raw logs are excluded. Managed AWS validation remains pending.

See [formal local evidence and analysis](experiments/results/local/formal/formal-20261212T125716Z-3fQwq4/README.md).

### Managed AWS setup (planned)

The maintainer approved the low-cost, temporary AWS scope on 2026-12-12. See the [AWS infrastructure plan and lifecycle contract](infrastructure/README.md). The plan defines two t4g.small instances, two DynamoDB tables, private S3, SSM access, native CloudWatch metrics, standardized tags, cost assumptions and guarded Terraform lifecycle operations with protected local state. Application resource selection and S3 image integration passed the local regression and offline tests (95 Java tests, seven Python tests); see [managed application configuration](docs/aws-application.md). Managed runner identity guard and individual-run support passed local regression and the eight-plan smoke matrix (105 Java tests, seven Python tests, all eight expected outcomes; read-only batch audit passed); see [managed experiment runner](docs/aws-experiment-runner.md). Managed fixture preparation passed its 17 offline tests; the seven existing Python auditor tests also passed; see [managed fixture preparation](docs/aws-fixture-preparation.md). The managed matrix and separate read-only auditor passed offline validation (12 new tests, 36 Python tests in total); see [managed matrix](docs/aws-matrix.md). The Terraform root configuration passed offline validation and three mocked tests; the generated AWS provider lock file is committed; see [Terraform configuration](docs/aws-terraform.md). Lab Manager private-state and saved-plan support passed offline validation (17 new tests, 53 Python tests in total); see [Lab Manager](docs/aws-lab-manager.md). Reviewed deployment and bootstrap passed offline validation (14 new tests, 67 Python tests in total; live CLI requires explicit acknowledgment); see [deployment](docs/aws-deploy.md). Operational commands and enhanced status passed offline validation (16 new tests, 83 Python tests in total); see [operations](docs/aws-operations.md). Reviewed destruction and recovery passed offline validation (17 new tests, 100 Python tests in total; live CLI requires explicit acknowledgment); see [cleanup](docs/aws-cleanup.md). Integration corrections and explicit live CLI gate passed offline validation (109 Python tests; local doctor still missing Session Manager plugin); see [live readiness](docs/aws-live-readiness.md). Operator permission review and live validation remain pending. Managed execution instructions are pending. Local execution requires no AWS account. Managed AWS execution is opt-in, uses dedicated tables and least-privilege IAM, and may incur charges. Before running, document the region, permissions, dated cost estimate, network exposure restrictions and explicit teardown of all provisioned resources (including load balancer and EC2-related resources if used). Never expose the intentionally unsafe variants to the public internet. No infrastructure has been provisioned.

## Limitations

This is a controlled synthetic experiment, not a real incident or production ecommerce design. DynamoDB Local does not establish managed-service performance and differs in some transaction conflict behavior. Validate material managed-service claims separately. Controlled experiments target one product at a time, regardless of the storefront catalog; payments, HTTP idempotency and large-scale performance are not investigated.

## Related material

- [Article 001](../../articles/001-black-friday/README.md)
- [Documentation standards](../../docs/standards/documentation-standards.md)
