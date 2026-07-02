# T-A1.4 — Azure Blob storage adapter (Azurite local → Azure Blob cloud)

| Field | Value |
|---|---|
| Epic / Story | A · A-S2 (Blob storage adapter) |
| Tags | [BASELINE] / [GAP] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** T-A1.1 (compose edge baseline) · **Blocks:** T-C1.1, T-C1.4
**Consumes contracts:** — · **Freezes contract:** CONTRACT-BLOB (Azure Blob adapter, Azurite→Azure Blob)

### Owns (may edit — exclusive)
- `backend/app/core/blob_storage.py` (the existing Azure-blob module — formalize the port interface; do NOT replace with S3/boto3)
- `docker-compose.yml` → Azurite is already present (dev profile); no new storage service to add

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A5), §7 (storage), §8
- `SE4ML_PRD_0_Overview.md` §4, §6 (Azurite locally for Azure-Blob parity)

### Build
The baseline **already** stores via Azure Blob (`backend/app/core/blob_storage.py`,
`azure-storage-blob`, `ensure_container`), with **Azurite** as the local emulator — so the
storage code path already matches the Azure Blob cloud target via the
`AZURE_STORAGE_CONNECTION_STRING` env swap. **Do NOT migrate to S3/boto3/MinIO/R2** — that
belongs to the separate P1/client track, out of SE4ML scope (PRD 0 §4).

The remaining work is to **formalize a small storage-port interface** (`put`/`get`/`delete`
over `documents.text_storage_ref` / `documents.file_storage_ref`) around the existing
module so Epic C forum media (T-C1.1, T-C1.4) consumes one stable seam. **Freezes
CONTRACT-BLOB.** No SDK change, no new dependency (`azure-storage-blob` is already pinned).

### Definition of Done (acceptance test)
- **AC-A6:** uploads round-trip through the Blob adapter against Azurite locally.
- Tests: unit (adapter put/get/delete); integration (upload → Azurite → retrieve).

### Out of scope
Azure Blob cloud config (T-D2.2), forum media wiring (Epic C consumes the adapter),
any S3/boto3/MinIO/R2 path (separate P1 client migration).

## Status — ✅ done (2026-07-02)
Merged in PRs #13 + #15. Storage port (`put`/`get`/`delete`) formalized around the
existing Azure Blob module; CONTRACT-BLOB frozen; live Azurite round-trip verified.
