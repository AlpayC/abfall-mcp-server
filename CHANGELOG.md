# Changelog

All notable changes to this project. Format based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versioning follows
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.5] – 2026-12-20

### Changed

- The deployment step authenticates via GitHub's OIDC token instead of a
  long-lived secret stored in the repository.

## [0.2.4] – 2026-12-20

### Fixed

- The automatic deployment from 0.2.3 failed: the deploy API only accepts
  `POST` now and answered the `GET` request with 405.

## [0.2.3] – 2026-12-20

### Added

- Releases now deploy themselves: after the container image is published,
  the release workflow triggers the deployment of the live instance and
  waits until `/health` reports the new version. Missing configuration
  fails the job instead of skipping it, so an undeployed release shows up.

## [0.2.2] – 2026-12-20

### Fixed

- An address could return the collection calendar of a different
  municipality with a similar name, reported as a normal result. When the
  right authority failed, the server fell back to the next candidate above
  `MIN_AUTO_FETCH`, which often matched only by name: Gera got Groß-Gerau,
  Ludwigshafen am Rhein got Bodman-Ludwigshafen, Chemnitz got Lichtenborn.
  The threshold is unchanged; the scoring now
  - accepts a shared word stem only for inflection endings (Bremen/Bremer),
  - treats a match on one part of a hyphenated name (Neu-Ulm,
    Darmstadt-Dieburg) or on a "-er Land" district as partial: offered for
    choice, never fetched unasked,
  - no longer lets a qualifier such as "am Rhein" carry a match, and treats
    conflicting qualifiers (Oder vs. Main) as different towns,
  - ignores streets named after a town in example locations,
  - ignores the stray municipality Nominatim reports for some kreisfreie
    cities (Chemnitz → "Lichtenau").

### Changed

- Data source updated to the current upstream
  `hacs_waste_collection_schedule`. Ostthüringen's authority was renamed
  upstream and gets a new ID.

## [0.2.1] – 2026-12-20

### Fixed

- The authority search on the website stayed empty on the deployed site. It
  loads `/traeger.json`, which `next dev` serves from `web/public/` but the
  Python server had no route for, so production answered 404.

### Changed

- Data source updated to the current upstream
  `hacs_waste_collection_schedule`; `data/providers.json` rebuilt from it.
- Dependency updates, including `pypdf` 7 and `pycryptodome` 4.

## [0.2.0] – 2026-08-27

### Changed

- **Renamed** from `mcp-abfall` to `abfall-mcp-server` — repository, package,
  CLI command, Python module, Docker image and cache directory. The
  environment variables changed accordingly: `MCP_ABFALL_*` → `ABFALL_MCP_*`.
  GitHub redirects the old repository URL, but anyone with a local clone should
  update their remote, and existing configs that call `mcp-abfall` need the new
  command name. The registry entry in `server.json` moved to
  `io.github.AlpayC/abfall-mcp-server`, which has to match the repository for
  the registry's namespace check.

### Added

- Website: filterable tool cards with `invocation`, `schema` and a `view source`
  link into `server.py`, resources as their own section, and a searchable
  directory of all 995 authorities.
- Tools now declare MCP `ToolAnnotations`: `read_only_hint` on all of them, and
  `open_world_hint` where a municipal portal is contacted.

### Fixed

- The site rendered in the system font stack instead of Geist: the font
  variables sat on `<body>` while `--font-body` and `--font-code` were declared
  on `:root` and referenced them there.

## [0.1.0] – 2026-08-26

First release.

### Added

- MCP server with five tools: `abfuhrtermine` (address → collection dates),
  `finde_traeger`, `traeger_details`, `abfuhrtermine_fuer_traeger`,
  `abdeckung`; plus the resource `abfall://traeger`.
- stdio (default) and Streamable HTTP (`--http`) transports.
- Registry of **995 waste authorities** from 150 source modules, built from
  [hacs_waste_collection_schedule](https://github.com/mampfes/hacs_waste_collection_schedule).
- Location search with German stemming: "Bremen" finds "Bremer Stadtreinigung",
  "Nürnberg" finds "Nürnberger Land".
- Address resolution via Nominatim with a coarsening chain, postcode and place
  validation.
- Generic argument resolution through the suggestion lists that the source
  modules carry in their exceptions — covers around 320 authorities without
  any dedicated code.
- Dedicated address dialogs for authorities with internal identifiers:
  Abfall.IO (41 authorities), Stadtreinigung Hamburg (`hnId`), Berliner
  Stadtreinigungsbetriebe (`schedule_id`).
- Matching of abbreviated street names ("Bahnhofstr." ↔ "Bahnhofstraße") and
  house number ranges including street-side parity ("5" is in "1-9", not in
  "2-8").
- `scripts/smoke.py` measures coverage against the real portals instead of
  asserting it.

### Behaviour

- When a value cannot be determined unambiguously, the server returns
  `status: "rueckfrage"` with a concrete list of options instead of guessing. A
  wrongly guessed town cheerfully returns the neighbouring municipality's
  calendar — a wrong answer that looks like a right one.
- An empty list of collections is reported as `status: "leer"`, not as "no
  collection": several portals answer invalid arguments with an empty list
  rather than an error.
- An authority is only queried unasked when it matches the address confidently
  enough (`MIN_AUTO_FETCH`).

[Unreleased]: https://github.com/AlpayC/abfall-mcp-server/compare/v0.2.5...HEAD
[0.2.5]: https://github.com/AlpayC/abfall-mcp-server/compare/v0.2.4...v0.2.5
[0.2.4]: https://github.com/AlpayC/abfall-mcp-server/compare/v0.2.3...v0.2.4
[0.2.3]: https://github.com/AlpayC/abfall-mcp-server/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/AlpayC/abfall-mcp-server/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/AlpayC/abfall-mcp-server/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/AlpayC/abfall-mcp-server/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/AlpayC/abfall-mcp-server/releases/tag/v0.1.0
