"""Copy Langfuse datasets from one project to another through JSON files in the repo.

    uv run --all-packages python scripts/langfuse_datasets.py export   # Langfuse -> JSON files
    uv run --all-packages python scripts/langfuse_datasets.py import   # JSON files -> Langfuse

Both commands read LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY from the repo-root .env (or the
shell). The server is --base-url if given, otherwise LANGFUSE_BASE_URL, otherwise Langfuse Cloud EU.

The files live in api/evals/datasets/, one per dataset. Items keep their ids, so importing twice
updates the same items instead of adding copies. Experiment runs are not copied: re-run them.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from dotenv import load_dotenv
from langfuse import Langfuse
from langfuse.api.core.api_error import ApiError

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASETS_DIR = REPO_ROOT / "api" / "evals" / "datasets"
CLOUD_URL = "https://cloud.langfuse.com"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "langfuse-web"}
PAGE_SIZE = 100


def connect(base_url: str | None) -> tuple[Langfuse, str]:
    """A Langfuse client used only for its REST API (tracing off), checked before use."""
    load_dotenv(REPO_ROOT / ".env")
    url = (base_url or os.environ.get("LANGFUSE_BASE_URL") or CLOUD_URL).rstrip("/")
    public_key = os.environ.get("LANGFUSE_PUBLIC_KEY")
    secret_key = os.environ.get("LANGFUSE_SECRET_KEY")
    if not public_key or not secret_key:
        sys.exit("Set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY in .env first.")

    # base_url is passed explicitly because it outranks any LANGFUSE_* address in the environment.
    client = Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=url,
        tracing_enabled=False,
        timeout=60,
    )
    if not client.auth_check():
        sys.exit(f"Langfuse rejected these keys at {url}.")
    return client, url


def file_for(dataset_name: str) -> Path:
    # Dataset names can contain "/" (folders in the Langfuse UI), which can't be in a file name.
    return DATASETS_DIR / f"{dataset_name.replace('/', '__')}.json"


def list_datasets(client: Langfuse) -> list[Any]:
    datasets, page = [], 1
    while True:
        response = client.api.datasets.list(page=page, limit=PAGE_SIZE)
        datasets.extend(response.data)
        if page >= response.meta.total_pages:
            return datasets
        page += 1


def list_items(client: Langfuse, dataset_name: str) -> list[Any]:
    """The current version of every item in the dataset, oldest first."""
    items, page = [], 1
    while True:
        response = client.api.dataset_items.list(
            dataset_name=dataset_name, page=page, limit=PAGE_SIZE
        )
        items.extend(response.data)
        if page >= response.meta.total_pages:
            return sorted(items, key=lambda item: (item.created_at, item.id))
        page += 1


def count_items(client: Langfuse, dataset_name: str) -> int:
    return client.api.dataset_items.list(dataset_name=dataset_name, limit=1).meta.total_items


def export(base_url: str | None) -> int:
    client, url = connect(base_url)
    datasets = list_datasets(client)
    print(f"Exporting {len(datasets)} dataset(s) from {url}")
    DATASETS_DIR.mkdir(parents=True, exist_ok=True)

    for dataset in datasets:
        items = list_items(client, dataset.name)
        snapshot = {
            "name": dataset.name,
            "description": dataset.description,
            "metadata": dataset.metadata,
            "input_schema": dataset.input_schema,
            "expected_output_schema": dataset.expected_output_schema,
            "items": [
                {
                    "id": item.id,
                    "status": str(item.status),
                    "input": item.input,
                    "expected_output": item.expected_output,
                    "metadata": item.metadata,
                }
                for item in items
            ],
        }
        path = file_for(dataset.name)
        path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  {dataset.name}: {len(items)} items -> {path.relative_to(REPO_ROOT)}")
    return 0


def ensure_dataset(client: Langfuse, snapshot: dict[str, Any]) -> str:
    """Create the dataset unless it already exists. Returns "created" or "existing"."""
    try:
        client.api.datasets.get(dataset_name=quote(snapshot["name"], safe=""))
        return "existing"
    except ApiError as error:
        if error.status_code != 404:
            raise
    optional = ("description", "metadata", "input_schema", "expected_output_schema")
    client.api.datasets.create(
        name=snapshot["name"],
        **{key: snapshot[key] for key in optional if snapshot.get(key) is not None},
    )
    return "created"


def import_(base_url: str | None) -> int:
    files = sorted(DATASETS_DIR.glob("*.json"))
    if not files:
        sys.exit(f"No dataset files in {DATASETS_DIR.relative_to(REPO_ROOT)}. Run export first.")

    client, url = connect(base_url)
    if urlparse(url).hostname in LOCAL_HOSTS:
        sys.exit(f"{url} is a local Langfuse. Import is for Langfuse Cloud: check the address.")
    print(f"Importing {len(files)} dataset(s) into {url}")

    failed = 0
    for path in files:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        name = snapshot["name"]
        state = ensure_dataset(client, snapshot)

        for item in snapshot["items"]:
            try:
                client.create_dataset_item(
                    dataset_name=name,
                    id=item["id"],
                    status=item["status"],
                    input=item["input"],
                    expected_output=item["expected_output"],
                    metadata=item["metadata"],
                )
            except Exception as error:  # keep going so one bad item doesn't stop the rest
                failed += 1
                print(f"    failed item {item['id']}: {error}")

        in_langfuse = count_items(client, name)
        print(f"  {name} ({state}): {len(snapshot['items'])} in file, {in_langfuse} in Langfuse")

    if failed:
        print(f"{failed} item(s) failed. Fix the cause and run import again; it is safe to repeat.")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("command", choices=["export", "import"])
    parser.add_argument("--base-url", help="Langfuse address, e.g. http://localhost:3000")
    args = parser.parse_args()
    return export(args.base_url) if args.command == "export" else import_(args.base_url)


if __name__ == "__main__":
    raise SystemExit(main())
