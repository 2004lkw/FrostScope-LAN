[FrostScope](../README.md) / [Installation](installation.md)

# Development

Use Python 3.13 in a virtual environment. Install `tzdata` as well if your system lacks a time-zone database. Set `FROSTSCOPE_DATA` to a fresh local directory before starting.

```sh
python -m pip install -r requirements.txt
python -m frostscope
```

Local development binds to loopback and prints a one-time setup code on first launch. The [Docker stack](installation.md) listens on port 8720 internally and publishes 4443 by default.

## Tests

Run these from the repository root with Python and Node.js installed.

```sh
python -m unittest discover -s tests -v
node --test tests/test_client_columns.js tests/test_layout.js
```

The [Verify workflow](../.github/workflows/verify.yml) also checks JavaScript syntax, starts the Compose stack, renders a sample page and tests a DNS merge using isolated Pi-hole containers.

## Refresh the offline vendor table

Download the MA-L, MA-M, MA-S and IAB CSV files from the [IEEE Registration Authority](https://standards.ieee.org/products-programs/regauth/) into `output/ieee`. Keep the filenames `oui.csv`, `mam.csv`, `oui36.csv` and `iab.csv`. Run `python tools/build_oui.py output/ieee` and review the generated `frostscope/oui_data.py` before releasing. Only prefixes and organization names are retained. The signed app includes the table and loads it on the first eligible lookup.

## Local image build

Use the app tag from [portainer-offline.yaml](../portainer-offline.yaml). Set the host address as described in [Docker Compose](installation.md#docker-compose).

```sh
docker build -t "$(docker compose -f portainer-offline.yaml config --images)" .
docker compose -f portainer-offline.yaml up -d
```

The [release workflow](../.github/workflows/release.yml) builds and tests both supported image architectures and publishes versioned images and archives for stable tags. The application signing key lives in the release workflow’s Actions secret. Only the public verification key ships with the image. Keep app-only data changes compatible with rollback.
