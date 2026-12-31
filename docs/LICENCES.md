# Licences of what we use

Musagetes itself is under the [MIT licence](../LICENSE). This says what the parts we use ask for. It is a reading of licence texts, no legal advice.

The repository holds our code, Phosphor's icons (MIT), one font for the home page (OFL-1.1) and the scripts of PostHog (Apache-2.0 and MIT), which are in a page only where the configuration names a project there; the packages are fetched from their makers.
Whoever hands out a finished **image** hands out everything below: section 4.

Licences were read from the metadata of the installed packages, in the versions of `server/requirements.lock`, and from the pages that are linked.

## 1. Python packages (`server/requirements.lock`)

The notes say what is due when the package is handed on, for example in an image.

| Package | Licence | Source |
|---|---|---|
| aiohappyeyeballs 2.7.1 | PSF-2.0 | https://github.com/aio-libs/aiohappyeyeballs |
| aiohttp 3.14.5 | Apache-2.0 and MIT (llhttp) | https://github.com/aio-libs/aiohttp |
| aiosignal 1.4.0 | Apache-2.0 | https://github.com/aio-libs/aiosignal |
| attrs 26.1.0 | MIT | https://github.com/python-attrs/attrs |
| botocore 1.45.8 | Apache-2.0 | https://github.com/boto/botocore |
| certifi 2026.11.20 | MPL-2.0 (note 1) | https://github.com/certifi/python-certifi |
| cffi 2.1.1 | MIT-0; its wheel holds libffi (MIT) | https://github.com/python-cffi/cffi |
| charset-normalizer 3.5.3 | MIT | https://github.com/jawah/charset_normalizer |
| cryptography 51.0.1 | Apache-2.0 or BSD-3-Clause; its wheel holds OpenSSL (Apache-2.0) | https://github.com/pyca/cryptography |
| frozenlist 1.8.0 | Apache-2.0 | https://github.com/aio-libs/frozenlist |
| http-ece 1.2.3 | MIT | https://github.com/web-push-libs/encrypted-content-encoding |
| idna 3.22 | BSD-3-Clause | https://github.com/kjd/idna |
| jmespath 1.1.0 | MIT | https://github.com/jmespath/jmespath.py |
| multidict 7.3.0 | Apache-2.0 | https://github.com/aio-libs/multidict |
| propcache 0.5.4 | Apache-2.0 | https://github.com/aio-libs/propcache |
| psycopg 3.3.11 | LGPL-3.0-only (note 2) | https://github.com/psycopg/psycopg |
| psycopg-binary 3.3.11 | LGPL-3.0-only (note 2); its wheel holds the libraries of section 2 | https://github.com/psycopg/psycopg |
| py-vapid 1.9.6 | MPL-2.0 (note 1) | https://github.com/web-push-libs/vapid |
| pycparser 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| python-dateutil 4.0.0 | BSD-3-Clause | https://github.com/dateutil/dateutil |
| pywebpush 2.5.0 | MPL-2.0 (note 1) | https://github.com/web-push-libs/pywebpush |
| requests 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| typing-extensions 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| tzdata 2026.6 | Apache-2.0 | https://github.com/python/tzdata |
| urllib3 2.8.1 | MIT | https://github.com/urllib3/urllib3 |
| websocket-client 1.9.2 | Apache-2.0 | https://github.com/websocket-client/websocket-client |
| yarl 1.25.1 | Apache-2.0 | https://github.com/aio-libs/yarl |

1. MPL-2.0 covers its own files. We change none; handed on, their source must be named.
2. LGPL-3.0 covers the library, not the program that imports it. Handed on, it asks for its notice and licence, and that the user may put another version in its place; as a package in `.venv` they can.

## 2. Inside the wheel of psycopg-binary for Linux

Looked at in the wheel for x86_64.

| Library | Licence | Source |
|---|---|---|
| libpq | PostgreSQL | https://www.postgresql.org/about/licence/ |
| libssl, libcrypto 3 | Apache-2.0 | https://github.com/openssl/openssl |
| libgssapi_krb5, libkrb5, libk5crypto, libkrb5support, libcom_err | MIT (Kerberos) | https://web.mit.edu/kerberos/ |
| libldap, liblber | OLDAP-2.8 | https://www.openldap.org/software/release/license.html |
| libsasl2 | BSD with an acknowledgment that must be kept (BSD-3-Clause-Attribution) | https://github.com/cyrusimap/cyrus-sasl/blob/master/COPYING |
| libkeyutils | LGPL-2.0-or-later | https://sources.debian.org/src/keyutils/ |
| libcrypt | LGPL-2.1-or-later (libxcrypt, or the one of glibc) | https://github.com/besser82/libxcrypt |

`libsasl2` asks that its acknowledgment is kept. Whoever puts Musagetes under a licence of the GPL family in such an image should look at that clause first.

## 3. In the repository

| What | From | Licence |
|---|---|---|
| Icons in `web/app.html` | Phosphor Icons, https://github.com/phosphor-icons/core | MIT; the text stands in `web/app.html` and has to stay |
| `web/icon.png` | drawn in this project, in its first commit | ours |
| `web/scenes.js`, the lights on the wall | drawn as SVG in this project, by its commits; no source is named | ours |
| `web/probe.js`, `web/clip.js`, `web/sw.js`, `web/backend.js`, `web/holding.js` | written here, no foreign part named | ours |
| Fonts of the app | none; it uses those of the device | |
| `site/figtree-800.woff2`, on the home page only | Figtree, https://github.com/erikdkennedy/figtree, cut to its Latin letters in weight 800 | OFL-1.1; `site/figtree-OFL.txt` goes with it |
| `posthog/module.slim.no-external.js`, `extension-bundles.js`, `posthog-recorder.js` | `dist/` of the package posthog-js 1.467.13, https://github.com/PostHog/posthog-js, unchanged; `check_posthog.mjs` compares their digests | Apache-2.0, parts of it MIT; `posthog/LICENSE` is the text of the package and goes with them. That text does not name rrweb, base64-arraybuffer and fflate (all MIT), which are packed into them: their copyright and licence stand in `posthog/NOTICES`, which goes with them as well |
| `site/*.webp` | screenshots, recordings and a tutorial cover with made-up content | ours |
| `site/tutorial.mp4` | a recording of the app with a fictional coffee shop, original music and two voices synthesized with [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) | ours. The Apache-2.0 model weights are used only to produce the voice tracks and are distributed separately by the model authors. |
| `database/proof/said.jsonl.gz` | what a speech service recognised, as text with times: 166 characters that we made up, read by the voice Tingting of macOS (`say`). No sound is in it, and nothing that anybody said | ours |

Only for the proof of the schema, fetched by `npm ci` and in no image:

| Package | Licence | Source |
|---|---|---|
| pg 8.23.1, pg-cloudflare 1.4.1, pg-connection-string 2.14.1, pg-pool 3.14.0, pg-protocol 1.16.1 | MIT | https://github.com/brianc/node-postgres |
| pg-types 2.2.0 | MIT | https://github.com/brianc/node-pg-types |
| pg-int8 1.0.1 | ISC | https://github.com/charmander/pg-int8 |
| pgpass 1.0.5 | MIT | https://github.com/hoegaarden/pgpass |
| postgres-array 2.0.0, postgres-bytea 1.0.1, postgres-date 1.0.7, postgres-interval 1.2.0 | MIT | https://github.com/bendrucker |
| split2 4.2.0 | ISC | https://github.com/mcollina/split2 |
| xtend 4.0.2 | MIT | https://github.com/Raynos/xtend |

## 4. In the image

These are programs of their own that we start or stand on. Their licences do not reach our code. Whoever publishes the image owes their texts (Debian keeps them in `/usr/share/doc`) and,
for the GPL and LGPL parts, their source in the same version, or a lasting way to it. Somebody who builds the image at home hands nothing on.

| Part | Licence | Source |
|---|---|---|
| Debian 13 with bash, coreutils and others | mostly GPL-2.0-or-later, GPL-3.0-or-later, LGPL, BSD, MIT | https://sources.debian.org |
| Python 3.12 | PSF-2.0 | https://github.com/python/cpython |
| the recipe of the Python image | MIT | https://github.com/docker-library/python |
| ffmpeg 7.1, as Debian builds it (`--enable-gpl`) | GPL-2.0-or-later | https://sources.debian.org/src/ffmpeg/ |
| rsync 3.5 | GPL-3.0-or-later | https://sources.debian.org/src/rsync/ |
| `pg_dump`, `psql`, `pg_restore` 17 | PostgreSQL | https://sources.debian.org/src/postgresql-17/ |

The database is an image of its own, `postgres:17`, fetched from its makers and not handed on by us: PostgreSQL licence, its recipe MIT, https://github.com/docker-library/postgres.

## 5. Before an image is published

- A file with the notices of section 1 and 2 in the image.
- The versions of the Debian packages written down for each image, so that their source can be named.
- This file made again whenever `server/requirements.lock` changes.
