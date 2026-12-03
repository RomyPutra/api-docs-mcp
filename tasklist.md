# Project Task List

Roadmap for publishing **api-docs-mcp**, an MCP server and CLI that generates Postman collections/environments and SoapUI REST projects from API routes discovered through CodeGraph, OpenAPI, or static scans.

## Priority order

- **P0 — Publish blockers:** correctness, safety, deterministic outputs, real MCP integration, clean installation, and CI.
- **P1 — Release quality:** documentation, metadata, compatibility notes, installer coverage, and release process.
- **P2 — Follow-up:** external application checks, broader framework support, performance, and optional SOAP/WSDL work.

## P0 — Correctness and safety

- [ ] Complete the test suite across endpoint discovery, Postman generation, SoapUI XML generation, CLI behavior, installer behavior, and real MCP behavior. (All 32 tests pass with the MCP SDK installed, including real stdio integration; SoapUI application import remains external.)
- [x] Add representative fixtures for OpenAPI JSON/YAML, Python APIs, and Node APIs. (Persistent fixtures are tested; a real CodeGraph database fixture remains intentionally absent because its schema is version-sensitive.)
- [x] Validate generated Postman collections against the v2.1 structure and assert environment variables and URLs. (Schema URI, URLs, bearer token reference, token capture, and environment values are tested.)
- [x] Validate generated SoapUI XML structurally. (Interface, base URL, resources, methods, parameters, request bodies, properties, escaping, and Unicode round-tripping are tested; importing into SoapUI remains external.)
- [ ] Finish edge-case discovery tests. (Empty projects, malformed specs, invalid CodeGraph fallback, duplicate static routes, unsupported input, and invalid output names are tested; CodeGraph duplicate-route behavior remains.)
- [x] Make generated writes atomic and UTF-8. (Atomic writes, temporary-file cleanup on replacement failure, exact output paths, and UTF-8 behavior are tested.)
- [x] Validate route/spec serialization safety. (JSON/XML serializers, XML-special values, Unicode, quotes, and structured body round-tripping are covered.)
- [x] Bound remote OpenAPI fetching. (HTTP(S)-only, 15-second timeout, 10 MiB limit, redirect validation, and documented behavior are tested.)
- [x] Keep MCP stdio clean. (Real stdio initialization, tool listing, and scan call succeed without protocol contamination.)
- [x] Harden optional CodeGraph indexing. (Indexing is opt-in, uses safe argument lists and timeouts, decodes subprocess output safely, and reports launch/timeout/failure notes.)

## P0 — Proper MCP and package verification

- [x] Verify MCP initialization, tool discovery, schemas, and tool calls with the real SDK. (All four tools initialized/listed and scan called successfully by the real SDK integration test. On this Windows host, set `PYTHONNOUSERSITE=1` when running tests to avoid an incompatible roaming-user `typing_extensions` shadowing the venv copy.)
- [x] Review MCP tool descriptions and write behavior. (Source types, read-only scan, generated files, defaults, and REST-only SoapUI scope are documented.)
- [ ] Verify structured success and expected-error results for every MCP generation tool. (Current results include files, endpoint count, source kind, and notes; generation-error response tests remain.)
- [ ] Test the installed package and MCP entry points from a clean environment with all declared dependencies. (Wheel and CLI were tested in isolated environments; dependency-complete MCP startup passes in the project `.venv` with user-site imports disabled, but a fresh wheel install with dependencies remains.)
- [ ] Ensure CI runs the same full test suite and package build on the declared Python versions. (Workflow exists for Ubuntu/Python 3.10–3.12 and builds a wheel; CI execution and cross-platform coverage remain.)

## P0 — Endpoint discovery and generated assets

- [ ] Define a normalized endpoint model shared by CodeGraph, OpenAPI, and static scanners; validate required fields before generation. (OpenAPI structural validation improved; shared model/validation remains.)
- [x] Expand OpenAPI handling tests. (OpenAPI 3 JSON/YAML, references, path/query/header parameters, request bodies, servers, bearer/API-key auth, and Swagger 2 basePath/parameter forms are covered.)
- [ ] Improve static scanning only with clear, tested framework support and uncertainty notes. (Current Python/Node scanners are fixture-tested; composed router prefixes and broader framework behavior remain limited/documented.)
- [ ] Add configurable environment variables and trustworthy request examples. (Laravel inline validation rules now yield safe sample fields; unknown bodies are marked placeholders. PanelX had 45 inferred bodies and 25 marked placeholders among 70 POST/PUT requests; workflow-specific variables remain source-dependent.)
- [x] Make generated Postman naming, grouping, auth, and common variable references consistent. (CodeGraph/static-scan output uses `{{base_url}}`, bearer auth reads empty secret `{{token}}`, every request has a status test, and `data.token` is captured automatically.)
- [ ] Add golden-file or semantic output comparison tests.
- [ ] Establish CodeGraph compatibility checks and isolate direct SQLite schema access behind an adapter.
- [ ] Add fixture-based tests for each supported CodeGraph schema/version.

## P1 — Release quality and GitHub readiness

- [x] Keep current SoapUI output explicitly scoped as a SoapUI REST project; do not advertise SOAP/WSDL support.
- [ ] Verify generated REST project import in a supported SoapUI version.
- [ ] Decide whether true SOAP/WSDL generation is in scope; if yes, create a separate design and implementation plan.
- [ ] Review package name, actual GitHub URLs, maintainer metadata, classifiers, license metadata, and versioning before publication. (License/classifiers exist; owner-specific identity and URLs still need to be supplied.)
- [x] Add LICENSE, `.gitignore`, `CONTRIBUTING.md`, issue forms, and a PR template.
- [x] Document supported Python versions, current CI OS coverage, MCP clients, discovery sources, output formats, limitations, security, filesystem writes, and network behavior.
- [x] Verify CLI `--help`, `--version`, and README command examples.
- [ ] Add a release checklist and release notes.
- [ ] Review installer/uninstaller behavior on Windows, macOS, and Linux; preserve unrelated configuration and test backup/restore behavior. (JSON preservation and malformed-config safety are tested; OS-specific paths remain.)

## P2 — Maintenance and follow-up

- [ ] Add formatting/lint/type-check policy and CI checks.
- [ ] Add dependency update and vulnerability scanning workflows.
- [ ] Add structured diagnostic logging to stderr with a quiet stdio-safe default.
- [ ] Publish a framework and route-extraction compatibility matrix.
- [ ] Add performance safeguards/tests for large repositories and large OpenAPI documents.
- [ ] Consider SOAP/WSDL support only as a separately scoped feature after REST output is stable.

## Definition of done for a public release

- [ ] Full tests pass in CI on declared Python versions.
- [ ] A clean install from the wheel works outside the source checkout with declared dependencies.
- [ ] A real MCP client can initialize the server, list tools, call scan/generation tools, and receive clear results.
- [ ] Postman JSON and SoapUI REST XML validate; SoapUI import is verified or documented as pending.
- [ ] README claims, security notes, limitations, package metadata, release notes, and contribution guidance are accurate.
- [ ] No credentials, generated output, `.venv`, or ZIP archives are committed.