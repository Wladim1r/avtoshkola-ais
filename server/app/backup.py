import argparse
import base64
import hashlib
import json
import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import boto3
from sqlalchemy import create_engine, text

from app.adapters.external import S3Storage
from app.settings import Settings

logger = logging.getLogger(__name__)


class BackupService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.engine = create_engine(settings.database_url, pool_pre_ping=True)
        self.source = S3Storage(settings)
        self.target = boto3.client(
            "s3",
            endpoint_url=settings.backup_s3_url,
            aws_access_key_id=settings.backup_s3_key,
            aws_secret_access_key=settings.backup_s3_key_secret,
            region_name=settings.backup_s3_region,
        )
        self.bucket = settings.backup_s3_bucket

    def objects(self, client, bucket: str, prefix: str = "") -> list[str]:
        result: list[str] = []
        paginator = client.get_paginator("list_objects_v2")

        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            result.extend(item["Key"] for item in page.get("Contents", []))

        return sorted(result)

    def initialize(self):
        target_settings = self.settings.model_copy(
            update={
                "s3_endpoint": self.settings.backup_s3_url,
                "s3_access_key": self.settings.backup_s3_key,
                "s3_secret_key": self.settings.backup_s3_key_secret,
                "s3_bucket": self.settings.backup_s3_bucket,
                "s3_region": self.settings.backup_s3_region,
            }
        )
        S3Storage(target_settings).ensure_bucket()

        with self.engine.begin() as connection:
            connection.execute(text("SELECT run_database_backup('init')"))

    def snapshot_files(self, label: str):
        source_keys = self.objects(self.source.client, self.source.bucket)
        known = set(self.objects(self.target, self.bucket, "scans/files/"))

        for key in source_keys:
            destination = f"scans/files/{key}"

            if destination not in known:
                data = self.source.get(key)
                self.target.put_object(
                    Bucket=self.bucket,
                    Key=destination,
                    Body=data,
                    ChecksumSHA256=base64.b64encode(hashlib.sha256(data).digest()).decode(),
                )

        self.target.put_object(
            Bucket=self.bucket,
            Key=f"scans/manifests/{label}.json",
            Body=json.dumps(source_keys).encode(),
            ContentType="application/json",
        )

    def run(self, kind: str, label: str):
        self.snapshot_files(f"{label}-before")

        with self.engine.begin() as connection:
            connection.execute(text("SELECT run_database_backup(:kind)"), {"kind": kind})

        self.snapshot_files(label)
        manifests = self.objects(self.target, self.bucket, "scans/manifests/")

        for key in manifests[:-28]:
            self.target.delete_object(Bucket=self.bucket, Key=key)

        retained = set()

        for key in manifests[-28:]:
            data = self.target.get_object(Bucket=self.bucket, Key=key)["Body"].read()
            retained.update(json.loads(data))

        for key in self.objects(self.target, self.bucket, "scans/files/"):
            if key.removeprefix("scans/files/") not in retained:
                self.target.delete_object(Bucket=self.bucket, Key=key)

    def restore_files(self, label: str):
        response = self.target.get_object(
            Bucket=self.bucket,
            Key=f"scans/manifests/{label}.json",
        )
        keys = json.loads(response["Body"].read())

        for key in keys:
            data = self.target.get_object(Bucket=self.bucket, Key=f"scans/files/{key}")[
                "Body"
            ].read()
            self.source.put(key, data, "application/octet-stream")


def main():
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["full", "incr", "restore-files"], nargs="?")
    parser.add_argument("label", nargs="?")
    args = parser.parse_args()
    service = BackupService(settings)
    service.initialize()

    if args.action == "restore-files":
        if not args.label:
            parser.error("Для восстановления файлов нужна метка резервной копии")

        service.restore_files(args.label)

        return

    if args.action:
        local = datetime.now(ZoneInfo(settings.timezone))
        service.run(args.action, local.strftime("%Y%m%d-%H%M%S"))

        return

    timezone = ZoneInfo(settings.timezone)
    completed_on = None

    while True:
        now = datetime.now(timezone)

        if now.hour == 1 and now.minute >= 5 and completed_on != now.date():
            try:
                kind = "full" if now.weekday() == 5 else "incr"
                service.run(kind, now.strftime("%Y%m%d-%H%M%S"))
                completed_on = now.date()
                logger.info("Backup completed: %s", kind)
            except Exception as error:
                logger.error("Backup failed: %s", type(error).__name__)

        time.sleep(30)


if __name__ == "__main__":
    main()
