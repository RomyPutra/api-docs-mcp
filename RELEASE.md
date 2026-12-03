# 0.1.0 release candidate (unreleased)

Generates Postman v2.1 collections, environments and SoapUI **REST** XML via CLI or four local stdio tools. SOAP/WSDL is outside 0.1 scope. Supply nonsecret environment defaults with repeated `--env-var region=local` on `generate`, or `env_vars: {"region":"local"}` on `generate_all` / `generate_postman`. `base_url` and `token` are reserved. Fill credentials only in your local client.

| Discovery source | What the release checks | Remaining uncertainty |
|---|---|---|
| OpenAPI JSON/YAML | Local refs, parameter examples, server URL, common auth schemes | Dynamic servers, complex schemas and per-operation security need review |
| CodeGraph SQLite | Route rows, duplicate method/path removal, required node/edge columns and fallback on incompatible layouts | Internal schema is not a stable versioned API; runtime prefixes and resource expansion can differ |
| Python / Node static scan | FastAPI-style decorator and Express-style literal route fixtures | Mounted routers, dynamic paths and middleware are not runtime-resolved |

## Before tagging or uploading
Set `API_DOCS_DEBUG=1` for stderr discovery diagnostics (`source_kind` and endpoint count). No customer values are logged by that diagnostic.

- [ ] Run the CI matrix on the exact release commit and inspect the dependency audit.
- [ ] Build sdist and wheel, install the wheel with dependencies outside the checkout, run all stdio tools and parse the three sample outputs.
- [ ] Import a fixture into Postman and a supported SoapUI version. Record versions and any limitations. Test only against an authorized local service.
- [ ] Check tracked and staged paths, history and distribution contents for secrets, credentials, generated customer assets and local archives. Never upload private example environments.
- [ ] Confirm package registry ownership/name availability, repository metadata, version, and maintainer identity. Publishing requires separate approval.