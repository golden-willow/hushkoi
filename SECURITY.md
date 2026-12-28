# Security and privacy

## Scope

Hushkoi is a local document review tool. Treat its findings as suggestions and inspect the final outputs yourself before sharing. Automated detection, OCR and pixel masking cannot identify every privacy concern or guarantee anonymity.

### Workspace controls

- The server listens on IPv4 loopback. It checks the client address and exact Host and Origin. A per-session CSRF token protects writes, and workspace IDs use a random HttpOnly, SameSite=Strict cookie. Tabs in the same browser profile and at the same address share a workspace. Use separate browser profiles for independent workspaces.
- Pages, API responses and downloads have no-store headers. The frontend uses local assets, a restrictive content security policy, DOM text escaping, and no persistent browser storage. The browser's clipboard and downloaded files remain under your control.
- Uploaded copies and intermediate files are under the checkout's private `.local/sessions` directory. Upload names are display labels. Random file paths and fixed export names avoid walking external paths. Passwords, names and identity mappings are kept in memory. Clear the session to remove its files. Idle workspaces expire after about an hour and a new server run clears stale session folders from its own runtime directory.
- Native PDF and OCR work runs in a bounded subprocess. Deadlines, file size limits, memory monitoring and pixel bounds limit resource consumption. The worker never opens a PDF attachment as a document, executes PDF scripts, evaluates instructions from documents or hands an original PDF to the web preview. The server disables access logging and returns sanitized error messages.
- The official model and tokenizer are loaded from verified project-local files. Hushkoi uses built-in ONNX operators and never loads remote model code. ONNX Runtime telemetry is disabled through its environment variable before import and through its API. The worker blocks Python DNS and socket audit events. On macOS, it also uses a socket-denying OS profile when the local system supports applying it. Independent network observation covers the native libraries and the browser.
- Exports are generated only following explicit page review and final approval. The final text check is tied to the exact edit revision and text contents. A new PDF contains newly synthesized RGB images only. Hushkoi verifies the pixel content and document structure before publishing export links.

### Residual risks

| Risk | What to account for |
| --- | --- |
| Missed identifiers and OCR mistakes | Inspect every page, especially scans, forms, handwriting, codes, and unusual formats. Compare dates and amounts with the original. |
| Reidentification | Facts, combinations of amounts, dates, locations, layouts and narrative can identify people without their names. |
| Browser extensions and caches | Extensions with page access can read the original content. Clipboard history managers can retain copied text. A dedicated browser profile lowers exposure. |
| Local malware and other local users | A loopback app cannot protect from malware running with your access. A native parser flaw could compromise the worker. The child process inherits the account’s filesystem access. |
| Memory, swap and crash diagnostics | Operating system memory, compressed memory, swap and diagnostics may contain source data. Dropping references does not zero every copy. |
| Temporary storage and SSDs | Workspace cleanup unlinks files. Deletion from an SSD does not guarantee forensic erasure. Abrupt shutdown may leave files until next start. |
| Backups and synchronized folders | Use a checkout and downloads folder outside cloud-sync or backup locations as appropriate. OS or browser backup policies can retain originals and exports. |
| Dependency vulnerabilities | Keep the locked runtime updated after reviewing advisories, then rerun redaction and offline tests. |
| PDF rendering differences | Review the final exported raster. Annotations may be absent and interactive PDF features are discarded. Uncovered visible content stays visible. |

## Verify offline operation

1. Complete setup and verify the model files. Close any active Hushkoi server.
2. Disconnect your computer from the internet and start Hushkoi through `./scripts/start.sh`. With one or more fictional samples, scan, preview, run the final text scan, and generate both exports at `http://127.0.0.1:8765`.
3. Use the browser's Network panel to confirm requests from this page target the loopback address. Connections made by browser extensions or background tasks are outside the app.
4. On macOS, use Activity Monitor's Network view or `nettop -p <pid>` on the server and worker PIDs during a full run. `lsof -nP -a -p <pid> -i` shows sockets open at the instant of inspection. These observations cover the time windows you inspect.
5. To verify the processing suite in an OS-enforced no-network profile on macOS with `sandbox-exec` available:

```sh
/usr/bin/sandbox-exec -p '(version 1) (allow default) (deny network*)' \
  /usr/bin/env HUSHKOI_TEST_MODEL=1 .venv/bin/python -m pytest -q
```

The test client exercises HTTP in-process, so this command needs no listening socket. The macOS profile can be unavailable inside another development sandbox. Loopback binding limits incoming access and does not restrict outbound connections by itself.

## Report a vulnerability

For the public release, use GitHub's private vulnerability reporting feature after it has been enabled by maintainers. Provide a version, reproduction steps and small fictional input. Keep real records and exposed identifiers out of reports and public issues.
