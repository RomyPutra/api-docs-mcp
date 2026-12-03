# Contributing

Thanks for your interest in contributing to api-docs-mcp.

## Development setup

Use Python 3.10 or newer. From the repository root, install the package and its runtime dependencies in editable mode:

```bash
python -m pip install -e .
```

Run the dependency-free unit tests with:

```bash
python -m unittest discover -s tests -v
```

## Pull requests

Use four-space indentation and annotate new public interfaces. CI runs `ruff check --select E9,F63,F7,F82 src tests` for syntax and undefined-name errors; formatting and stricter typing remain review checks. The test run requires the project's runtime dependencies, including the real MCP SDK. Do not substitute the source directory for an installed wheel in release tests.

- Add or update tests for behavior changes.
- Keep README claims aligned with behavior that has actually been tested.
- Do not commit API credentials, personal agent configuration, generated output, or private project data.
- Preserve stdio protocol cleanliness: MCP server diagnostics must not be printed to stdout.
- Clearly identify any limitations in route discovery or generated Postman/SoapUI assets.

## Scope notes

The current SoapUI output targets REST APIs. SOAP/WSDL support is not currently implemented; changes adding it should
include a separately scoped design, fixtures, and compatibility tests.