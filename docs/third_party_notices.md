# Third-party notices

The add-on uses the Qt image plugins already available in the host Anki installation. No Qt, Anki or standalone image codec binaries are redistributed. See [Qt image formats](https://doc.qt.io/qt-6/qtimageformats-index.html) and [QImageReader](https://doc.qt.io/qt-6/qimagereader.html). The optional standalone transport depends on [MCP Python SDK 1.30.0](https://pypi.org/project/mcp/1.30.0/) and [jsonschema 4.26.0](https://pypi.org/project/jsonschema/4.26.0/) under MIT. It ships source for our adapter and the two version requirements. Users install dependencies in a separate environment. Their distributions and transitive dependencies retain their own notices.

The Skills use the [Agent Skills specification](https://agentskills.io/specification). The comparison used AnkiMCP as a separately installed product. The release archives exclude its code and its full prompt. [AnkiMCP notices](https://ankimcp.ai/docs/open-source-licenses/) cover that project. Historical evaluation materials and the corresponding private review reports are excluded from this distribution.

## Document adapters retained from v0.14.1

AnkiForge Core does not copy or bundle Docling, Docling Core, MarkItDown, Pandoc, Chonkie, OCR models, FFmpeg, or downloaded models. Optional integration decisions, checked versions, licenses, dependencies, and boundaries are recorded in `docs/research/document_processing_open_source_review.md` and `docs/research/third_party_license_and_security_matrix.md`. Docling/MarkItDown are optional integrations; Pandoc remains an external executable with its own GPL obligations.
