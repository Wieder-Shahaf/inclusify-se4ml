# T-A1.4 — S3/boto3 storage adapter + MinIO in compose

| Field | Value |
|---|---|
| Epic / Story | A · A-S2 (S3 storage adapter) |
| Tags | [GAP] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** T-A1.1 (compose edge baseline) · **Blocks:** T-C1.1, T-C1.4
**Consumes contracts:** — · **Freezes contract:** CONTRACT-S3 (S3/boto3 adapter, MinIO→R2)

### Owns (may edit — exclusive)
- `backend/app/core/storage/` (new S3 adapter, **replacing `backend/app/core/blob_storage.py`** — the current Azure-blob module)
- `docker-compose.yml` → add MinIO (coordinate: T-A1.1 owns the edge edits)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A5), §7 (storage), §8
- `SE4ML_PRD_0_Overview.md` §4, §6 (MinIO recommended for R2 parity)

### Build
Introduce an **S3/boto3 storage adapter** and run **MinIO** locally so the storage code path is identical to R2 (env swap later, Epic D). Replace `backend/app/core/blob_storage.py` (Azure `azure-storage-blob`, `ensure_container`) — the refs are `documents.text_storage_ref` / `documents.file_storage_ref`. **Freezes CONTRACT-S3** — Epic C media uploads (T-C1.1, T-C1.4) consume it. Avoids a deploy-time SDK rewrite.

### Definition of Done (acceptance test)
- **AC-A6:** uploads round-trip through the S3 adapter against MinIO.
- Tests: unit (adapter put/get/delete); integration (upload → MinIO → retrieve).

### Out of scope
R2 cloud config (T-D2.2), forum media wiring (Epic C consumes the adapter).
