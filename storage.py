import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from functools import lru_cache

from azure.core.exceptions import AzureError, ResourceExistsError
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import ContainerClient, ContentSettings

logger = logging.getLogger(__name__)


@lru_cache
def report_container() -> ContainerClient | None:
    account_url = os.getenv("REPORT_BLOB_ACCOUNT_URL")
    connection = os.getenv("REPORT_BLOB_CONNECTION_STRING")
    name = os.getenv("REPORT_BLOB_CONTAINER", "review-summaries")
    if account_url:
        return ContainerClient(account_url, name, credential=ManagedIdentityCredential(), retry_total=0)
    if connection:
        return ContainerClient.from_connection_string(connection, name, retry_total=0)
    return None


def save_summary(data: bytes, report: dict, mapping: tuple[int, ...] | None = None) -> str:
    try:
        container = report_container()
        if container is None:
            return "local"
        batch = hashlib.sha256(data).hexdigest()
        if mapping is not None:
            batch += "-" + "-".join(map(str, mapping))
        summary = {
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "total": report["total"],
            "counts": report["counts"],
        }
        container.upload_blob(
            f"{batch}.json", json.dumps(summary), overwrite=False,
            content_settings=ContentSettings(content_type="application/json"),
            connection_timeout=4, read_timeout=4,
        )
        return "saved"
    except ResourceExistsError:
        return "saved"
    except (AzureError, ValueError):
        logger.warning("Could not save review summary to Blob Storage")
        return "unavailable"
