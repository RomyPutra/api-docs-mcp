# Project Task List

Roadmap for publishing **api-docs-mcp**, an MCP server and CLI that generates Postman collections/environments and SoapUI REST projects from API routes discovered through CodeGraph, OpenAPI, or static scans.

## Priority order

- **P0 — Publish blockers:** correctness, safety, deterministic outputs, real MCP integration, clean installation, and CI.
- **P1 — Release quality:** documentation, metadata, compatibility notes, installer coverage, and release process.
- **P2 — Follow-up:** external application checks, broader framework support, performance, and optional SOAP/WSDL work.

## P0 — Correctness and safety

- [x] Complete the test suite across endpoint discovery, Postman generation, SoapUI XML generation, CLI behavior, installer behavior, and real MCP behavior. 35 tests passed from the installed wheel, including real stdio calls.
- [x] Add representative fixtures for OpenAPI JSON/YAML, Python APIs, and Node APIs. (Persistent fixtures are tested; a real CodeGraph database fixture remains intentionally absent because its schema is version-sensitive.)
- [x] Validate generated Postman collections against the v2.1 structure and assert environment variables and URLs. (Schema URI, URLs, bearer token reference, token capture, and environment values are tested.)
- [x] Validate generated SoapUI XML structurally. (Interface, base URL, resources, methods, parameters, request bodies, properties, escaping, and Unicode round-tripping are tested; importing into SoapUI remains external.)
- [x] Finish edge-case discovery tests. SQLite duplicate route and incompatible layout fixtures now run offline.
- [x] Make generated writes atomic and UTF-8. (Atomic writes, temporary-file cleanup on replacement failure, exact output paths, and UTF-8 behavior are tested.)
- [x] Validate route/spec serialization safety. (JSON/XML serializers, XML-special values, Unicode, quotes, and structured body round-tripping are covered.)
- [x] Bound remote OpenAPI fetching. (HTTP(S)-only, 15-second timeout, 10 MiB limit, redirect validation, and documented behavior are tested.)
- [x] Keep MCP stdio clean. (Real stdio initialization, tool listing, and scan call succeed without protocol contamination.)
- [x] Harden optional CodeGraph indexing. (Indexing is opt-in, uses safe argument lists and timeouts, decodes subprocess output safely, and reports launch/timeout/failure notes.)

## P0 — Proper MCP and package verification

- [x] Verify MCP initialization, tool discovery, schemas, and tool calls with the real SDK. (All four tools initialized/listed and scan called successfully by the real SDK integration test. On this Windows host, set `PYTHONNOUSERSITE=1` when running tests to avoid an incompatible roaming-user `typing_extensions` shadowing the venv copy.)
- [x] Review MCP tool descriptions and write behavior. (Source types, read-only scan, generated files, defaults, and REST-only SoapUI scope are documented.)
- [x] Verify structured success and expected-error results for every MCP generation tool. All generation tools checked for paths, counts, source, parsable files and MCP isError on a missing source.
- [x] Test the installed package and MCP entry points from a clean environment with all declared dependencies. Windows Python 3.11: built sdist and wheel; fresh venv, pip check, CLI and installed SDK subprocess all passed.
- [ ] Verify the configured Ubuntu, Windows, and macOS CI matrix for Python 3.10 through 3.12 on the release commit (hosted result pending).

## P0 — Endpoint discovery and generated assets

- [x] Define a normalized endpoint model shared by CodeGraph, OpenAPI, and static scanners; validate required fields before generation. All discovery paths validate and normalize into one renderer contract in core.collect.
- [x] Expand OpenAPI handling tests. (OpenAPI 3 JSON/YAML, references, path/query/header parameters, request bodies, servers, bearer/API-key auth, and Swagger 2 basePath/parameter forms are covered.)
- [x] Improve static scanning only with clear, tested framework support and uncertainty notes. Dependency trees are pruned; literal Express routes are tested and interpolated paths omitted, with fallback warnings.
- [x] Add configurable environment variables and trustworthy request examples. CLI --env-var and MCP env_vars accept nonsecret defaults; inferred bodies remain examples.
- [x] Make generated Postman naming, grouping, auth, and common variable references consistent. (CodeGraph/static-scan output uses `{{base_url}}`, bearer auth reads empty secret `{{token}}`, every request has a status test, and `data.token` is captured automatically.)
- [x] Add golden-file or semantic output comparison tests. The installed MCP test compares fixture endpoint method, URL, environment and REST interface rather than volatile UUIDs.
- [x] Establish CodeGraph compatibility checks and isolate direct SQLite schema access behind an adapter. The read-only adapter checks required nodes/edges columns and reports incompatibility.
- [x] Add fixture-based tests for each supported CodeGraph schema/version. Temporary SQLite fixture covers the documented column contract and incompatible schema; no version-wide guarantees.

## P1 — Release quality and GitHub readiness

- [x] Keep current SoapUI output explicitly scoped as a SoapUI REST project; do not advertise SOAP/WSDL support.
- [ ] Verify generated REST project import in a supported SoapUI version.
- [x] Decide whether true SOAP/WSDL generation is in scope; if yes, create a separate design and implementation plan. Version 0.1 is REST-only per RELEASE.md.
- [ ] Confirm PyPI name/ownership and maintainer attribution before upload. Repository and issue URLs now match origin.
- [x] Add LICENSE, `.gitignore`, `CONTRIBUTING.md`, issue forms, and a PR template.
- [x] Document supported Python versions, current CI OS coverage, MCP clients, discovery sources, output formats, limitations, security, filesystem writes, and network behavior.
- [x] Verify CLI `--help`, `--version`, and README command examples.
- [x] Add a release checklist and release notes. See RELEASE.md.
- [ ] Review installer/uninstaller behavior on Windows, macOS, and Linux; preserve unrelated configuration and test backup/restore behavior. (JSON preservation and malformed-config safety are tested; OS-specific paths remain.)

## P2 — Maintenance and follow-up

- [x] Add formatting/lint/type-check policy and CI checks. Contribution policy and Ruff correctness gate added; local lint passed.
- [x] Add dependency update and vulnerability scanning workflows. Dependabot plus scheduled pip-audit workflow configured; no hosted result claimed.
- [x] Add structured diagnostic logging to stderr with a quiet stdio-safe default. API_DOCS_DEBUG=1 enables stderr discovery counts; default is quiet.
- [x] Publish a framework and route-extraction compatibility matrix. See the source/coverage/limitations matrix in RELEASE.md.
- [x] Add performance safeguards/tests for large repositories and large OpenAPI documents. Top-down traversal prunes dependencies; regression covers vendor exclusion; remote specs retain size limit.
- [x] Consider SOAP/WSDL support only as a separately scoped feature after REST output is stable. Deferred beyond 0.1; not implemented or advertised.

## Definition of done for a public release

- [ ] Full tests pass in CI on declared Python versions.
- [x] A clean install from the wheel works outside the source checkout with declared dependencies. Verified outside checkout from the built wheel with declared dependencies.
- [x] A real MCP client can initialize the server, list tools, call scan/generation tools, and receive clear results. Verified initialization, discovery, scan, generation and error results against the installed wheel.
- [x] Postman JSON and SoapUI REST XML validate; SoapUI import is verified or documented as pending. Artifacts parsed and semantically checked; actual SoapUI application import explicitly pending in RELEASE.md.
- [ ] README claims, security notes, limitations, package metadata, release notes, and contribution guidance are accurate.
- [ ] No credentials, generated output, `.venv`, or ZIP archives are committed.
