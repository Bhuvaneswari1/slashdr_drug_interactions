"""Download the eight DDInter 2.0 drug–drug interaction CSVs."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.request import urlopen

from server import CATEGORIES, Checker

DOWNLOAD_PAGE = "https://ddinter2.scbdd.com/download/"
BASE = "https://ddinter2.scbdd.com/static/media/download/"


def download(name, destination):
    print(f"Connecting for {name}…", flush=True)
    downloaded = 0
    last_report = monotonic()
    with urlopen(BASE + name, timeout=30) as response, destination.open("wb") as file:
        while chunk := response.read(65536):
            file.write(chunk)
            downloaded += len(chunk)
            now = monotonic()
            if now - last_report >= 1:
                print(f"  {downloaded / 1024**2:.1f} MiB received", flush=True)
                last_report = now
        length = response.headers.get("Content-Length")
        if length and downloaded != int(length):
            raise ValueError(f"Incomplete transfer for {name}")
    print(f"  Finished {name} ({downloaded / 1024**2:.2f} MiB)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        args.directory.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.directory) as folder:
            staging = Path(folder)
            for code in CATEGORIES:
                name = f"ddinter_downloads_code_{code}.csv"
                download(name, staging / name)
            Checker(staging)
            for file in staging.iterdir():
                file.replace(args.directory / file.name)
    except (OSError, ValueError, AttributeError) as exc:
        parser.exit(1, f"Could not download or validate the CSVs: {exc}\n"
                    f"You can also download them in your browser from {DOWNLOAD_PAGE}\n")
    print(f"Validated and saved all eight exports to {args.directory}")


if __name__ == "__main__":
    main()
