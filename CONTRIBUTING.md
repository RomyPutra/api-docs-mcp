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

- Add or update tests for behavior changes.
- Keep README claims aligned with behavior that has actually been tested.
- Do not commit API credentials, personal agent configuration, generated output, or private project data.
- Preserve stdio protocol cleanliness: MCP server diagnostics must not be printed to stdout.
- Clearly identify any limitations in route discovery or generated Postman/SoapUI assets.

## Scope notes

The current SoapUI output targets REST APIs. SOAP/WSDL support is not currently implemented; changes adding it should
include a separately scoped design, fixtures, and compatibility tests.