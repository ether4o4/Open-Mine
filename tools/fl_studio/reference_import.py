"""Import Spotify playlist CSV metadata without fetching or analyzing audio.

The resulting profile preserves evidence and provenance. Playlist membership is
not a stream count, and distinct Spotify track IDs need not be distinct recordings.
Only exact duplicate CSV bytes share a counting group; differently ordered or
edited playlists remain separate collections. Private exports belong outside the
source repository.
"""

import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import zipfile


MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_CSV_BYTES = 16 * 1024 * 1024
MAX_TOTAL_CSV_BYTES = 64 * 1024 * 1024
MAX_ZIP_ENTRIES = 512
MAX_ROWS_PER_FILE = 100000
MAX_TOTAL_ROWS = 250000
MAX_FIELD_CHARS = 8192
MAX_COLUMNS = 64
TRACK_HEADERS = {"Track URI", "Track Name", "Artist URI(s)", "Artist Name(s)"}
ALBUM_HEADERS = {"Album URI", "Album Name", "Album Artist URI(s)", "Album Artist Name(s)"}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _identity_hash(values):
    return _sha(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _member_name(name):
    if not isinstance(name, str) or not name or len(name) > 1024 or "\\" in name or "\x00" in name:
        raise ValueError("Invalid ZIP member name")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in (".", "..") for part in name.split("/")) or ":" in name:
        raise ValueError("ZIP member paths must be relative and cannot traverse directories")
    return name


def _sources(payload, filename):
    """Read bounded members in memory; never extract paths from the archive."""
    if filename.lower().endswith(".csv"):
        if len(payload) > MAX_CSV_BYTES:
            raise ValueError("CSV exceeds the per-file size limit")
        return [(filename, payload)], []
    if not filename.lower().endswith(".zip"):
        raise ValueError("Input must be a Spotify CSV file or ZIP of CSV files")
    members = []
    ignored = []
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ValueError("ZIP exceeds the entry limit")
            seen = set()
            total = 0
            for info in sorted(infos, key=lambda item: item.orig_filename):
                # ZipInfo may normalize separators or truncate NULs. Validate
                # the original archive spelling before using its name.
                name = _member_name(info.orig_filename)
                if name in seen:
                    raise ValueError("ZIP contains duplicate member names")
                seen.add(name)
                if info.is_dir():
                    continue
                if not name.lower().endswith(".csv"):
                    ignored.append(name)
                    continue
                if info.flag_bits & 1:
                    raise ValueError("Encrypted CSV members are unsupported")
                if info.file_size > MAX_CSV_BYTES:
                    raise ValueError("CSV member exceeds the per-file size limit")
                total += info.file_size
                if total > MAX_TOTAL_CSV_BYTES:
                    raise ValueError("ZIP exceeds the total uncompressed CSV size limit")
                with archive.open(info) as stream:
                    data = stream.read(MAX_CSV_BYTES + 1)
                if len(data) > MAX_CSV_BYTES or len(data) != info.file_size:
                    raise ValueError("CSV member size is invalid")
                members.append((name, data))
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
        raise ValueError("Cannot read Spotify ZIP: " + str(error)) from error
    if not members:
        raise ValueError("ZIP contains no CSV files")
    return members, ignored


def _rows(data, filename):
    if b"\x00" in data:
        raise ValueError(filename + ": NUL bytes are not permitted in CSV text")
    try:
        text = data.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as error:
        raise ValueError(filename + ": CSV must be valid UTF-8") from error
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader)
    except (StopIteration, csv.Error) as error:
        raise ValueError(filename + ": missing or malformed CSV header") from error
    if not header or len(header) > MAX_COLUMNS or any(not value or len(value) > MAX_FIELD_CHARS for value in header) or len(set(header)) != len(header):
        raise ValueError(filename + ": empty, duplicate, or oversized CSV headers")
    header_set = set(header)
    if TRACK_HEADERS.issubset(header_set):
        kind = "liked_tracks" if PurePosixPath(filename).name.lower() == "liked.csv" else "playlist"
    elif ALBUM_HEADERS.issubset(header_set) and not any(value.startswith("Track ") for value in header):
        kind = "saved_albums"
    else:
        raise ValueError(filename + ": unsupported or incomplete Spotify CSV headers")
    records = []
    blank_rows = 0
    try:
        while True:
            start_line = reader.line_num + 1
            try:
                cells = next(reader)
            except StopIteration:
                break
            if not cells:
                blank_rows += 1
                continue
            if len(cells) != len(header):
                raise ValueError("row %s has %s cells; expected %s" % (start_line, len(cells), len(header)))
            if any(len(cell) > MAX_FIELD_CHARS for cell in cells):
                raise ValueError("row %s contains an oversized field" % start_line)
            records.append((start_line, reader.line_num, dict(zip(header, cells))))
            if len(records) > MAX_ROWS_PER_FILE:
                raise ValueError("CSV exceeds the row limit")
    except (csv.Error, ValueError) as error:
        raise ValueError(filename + ": " + str(error)) from error
    return kind, records, blank_rows


def _optional_int(value, name, maximum):
    value = value.strip()
    if not value:
        return None
    if not re.fullmatch(r"[0-9]{1,12}", value):
        raise ValueError(name + " must be a nonnegative integer")
    result = int(value)
    if result > maximum:
        raise ValueError(name + " exceeds the supported range")
    return result


def _credits(uri_text, name_text):
    """Keep the raw credit; only pair names when URI/name counts agree."""
    uris = [value.strip() for value in re.split(r"[,;]", uri_text) if value.strip()]
    if any(not re.fullmatch(r"spotify:artist:[A-Za-z0-9]+", value) for value in uris):
        raise ValueError("Artist URI(s) contains an unsupported artist URI")
    if not uris:
        if not name_text.strip():
            return [], "missing"
        return [{"identity": "credit:" + _identity_hash(name_text), "uri": None,
                 "name": name_text, "identity_kind": "unresolved_credit"}], "unresolved"
    if len(uris) == 1:
        names = [name_text]
        status = "single_uri"
    else:
        names = [value.strip() for value in name_text.split(",")]
        status = "matched_uri_count" if len(names) == len(uris) and all(names) else "ambiguous_names"
        if status == "ambiguous_names":
            names = [None] * len(uris)
    result = []
    seen = set()
    for uri, name in zip(uris, names):
        if uri not in seen:
            result.append({"identity": uri, "uri": uri, "name": name, "identity_kind": "spotify_artist_uri"})
            seen.add(uri)
    return result, status


def _track(row):
    uri = row["Track URI"].strip()
    if uri and not re.fullmatch(r"spotify:(?:track|episode|local):[^\s\x00-\x1f]+", uri):
        raise ValueError("Track URI must be a Spotify track, episode, or local URI")
    title = row["Track Name"].strip()
    artist_raw = row["Artist Name(s)"]
    if not title:
        raise ValueError("Track Name cannot be empty")
    duration = _optional_int(row.get("Track Duration (ms)", ""), "Track Duration (ms)", 604800000)
    popularity = _optional_int(row.get("Popularity", ""), "Popularity", 100)
    explicit_raw = row.get("Explicit", "").strip().lower()
    if explicit_raw not in ("", "true", "false"):
        raise ValueError("Explicit must be true, false, or empty")
    credits, credit_status = _credits(row["Artist URI(s)"], artist_raw)
    values = {
        "track_uri": uri or None, "track_name": title,
        "artist_names_raw": artist_raw, "artist_uris_raw": row["Artist URI(s)"],
        "artists": credits, "artist_name_mapping": credit_status,
        "album_uri": row.get("Album URI", "").strip() or None,
        "album_name": row.get("Album Name", "").strip(),
        "album_release_date": row.get("Album Release Date", "").strip() or None,
        "duration_ms": duration, "preview_url": row.get("Track Preview URL", "").strip() or None,
        "explicit": None if not explicit_raw else explicit_raw == "true",
        "popularity": popularity, "isrc": row.get("ISRC", "").strip() or None,
    }
    identity = uri or "metadata:" + _identity_hash([title, artist_raw, values["album_name"], duration, values["isrc"]])
    return identity, values


def parse_export(path):
    """Read one local export into a JSON-compatible metadata evidence profile."""
    source = Path(path)
    if source.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("Source exceeds 64 MiB")
    with source.open("rb") as stream:
        payload = stream.read(MAX_SOURCE_BYTES + 1)
    if len(payload) > MAX_SOURCE_BYTES:
        raise ValueError("Source exceeds the size limit")
    members, ignored = _sources(payload, source.name)
    collections = []
    saved_albums = []
    by_id = {}
    canonical = {}
    total_rows = 0
    for filename, data in members:
        kind, rows, blanks = _rows(data, filename)
        total_rows += len(rows)
        if total_rows > MAX_TOTAL_ROWS:
            raise ValueError("Export exceeds the total row limit")
        content_hash = _sha(data)
        summary = {"filename": filename, "kind": kind, "content_sha256": content_hash,
                   "raw_row_count": len(rows), "blank_row_count": blanks}
        if kind == "saved_albums":
            saved_albums.append(summary)
            continue
        # Keep liked-library evidence separate even if its bytes happen to
        # match a playlist. Duplicate playlists share one counting identity.
        group = kind + ":" + content_hash
        representative = canonical.setdefault(group, filename)
        summary.update(counting_group=group, canonical_filename=representative,
                       duplicate_of=representative if representative != filename else None)
        identities = set()
        for line, end_line, row in rows:
            try:
                identity, values = _track(row)
            except ValueError as error:
                raise ValueError("%s row %s: %s" % (filename, line, error)) from error
            identities.add(identity)
            if identity not in by_id:
                by_id[identity] = dict(values, identity=identity,
                                      identity_kind="spotify_uri" if values["track_uri"] else "metadata_fallback",
                                      memberships=[], metadata_variants=[])
            track = by_id[identity]
            variant_hash = _identity_hash(values)
            variants = track["metadata_variants"]
            if not any(variant["sha256"] == variant_hash for variant in variants):
                variants.append({"sha256": variant_hash, "metadata": values})
            # Explicit allowlist: Added By and other uploader/account fields
            # are not copied into the normalized profile.
            track["memberships"].append({"filename": filename, "kind": kind,
                "counting_group": group, "csv_row_number": line, "csv_end_row_number": end_line,
                "added_at": row.get("Added At", "").strip() or None, "metadata_sha256": variant_hash})
        summary.update(unique_track_count=len(identities), repeated_track_rows=len(rows) - len(identities))
        collections.append(summary)

    tracks = []
    artist_totals = {}
    isrc_groups = {}
    for identity, track in sorted(by_id.items()):
        memberships = track["memberships"]
        groups = {item["counting_group"] for item in memberships}
        playlist_groups = {item["counting_group"] for item in memberships if item["kind"] == "playlist"}
        track.update(distinct_collection_count=len(groups), distinct_playlist_count=len(playlist_groups))
        tracks.append(track)
        for variant in track["metadata_variants"]:
            metadata = variant["metadata"]
            if metadata["isrc"]:
                isrc_groups.setdefault(metadata["isrc"], set()).add(identity)
            for artist in metadata["artists"]:
                entry = artist_totals.setdefault(artist["identity"], {"identity": artist["identity"],
                    "identity_kind": artist["identity_kind"], "names": set(), "track_ids": set(),
                    "collection_groups": set(), "playlist_groups": set()})
                if artist["name"]:
                    entry["names"].add(artist["name"])
                entry["track_ids"].add(identity)
                # Associate only the memberships carrying this metadata credit.
                relevant = [item for item in memberships if item["metadata_sha256"] == variant["sha256"]]
                entry["collection_groups"].update(item["counting_group"] for item in relevant)
                entry["playlist_groups"].update(item["counting_group"] for item in relevant if item["kind"] == "playlist")
    artists = [{"identity": item["identity"], "identity_kind": item["identity_kind"],
                "names": sorted(item["names"]), "unique_track_count": len(item["track_ids"]),
                "distinct_playlist_count": len(item["playlist_groups"]),
                "distinct_collection_count": len(item["collection_groups"])} for item in artist_totals.values()]
    artists.sort(key=lambda item: (-item["unique_track_count"], -item["distinct_playlist_count"], item["identity"]))
    ranked = [{"identity": track["identity"], "distinct_playlist_count": track["distinct_playlist_count"],
               "distinct_collection_count": track["distinct_collection_count"]} for track in tracks]
    ranked.sort(key=lambda item: (-item["distinct_playlist_count"], -item["distinct_collection_count"], item["identity"]))
    return {
        "schema_version": 1, "profile_type": "spotify_playlist_metadata",
        "source_filename": source.name, "source_sha256": _sha(payload), "source_size_bytes": len(payload),
        "coverage": {
            "csv_files": len(members), "track_collection_files": len(collections),
            "playlist_files": sum(item["kind"] == "playlist" for item in collections),
            "liked_files": sum(item["kind"] == "liked_tracks" for item in collections),
            "saved_album_files": len(saved_albums), "saved_album_rows": sum(item["raw_row_count"] for item in saved_albums),
            "raw_track_rows": sum(item["raw_row_count"] for item in collections),
            "unique_track_identities": len(tracks),
            "distinct_spotify_uris": sum(track["track_uri"] is not None for track in tracks),
            "metadata_fallback_identities": sum(track["track_uri"] is None for track in tracks),
            "collection_counting_groups": len(canonical),
            "playlist_counting_groups": sum(key.startswith("playlist:") for key in canonical),
            "duplicate_collection_files": sum(item["duplicate_of"] is not None for item in collections),
            "tracks_with_preview_urls": sum(any(v["metadata"]["preview_url"] for v in track["metadata_variants"]) for track in tracks),
            "distinct_nonblank_isrcs": len(isrc_groups),
            "tracks_with_ambiguous_artist_names": sum(any(v["metadata"]["artist_name_mapping"] == "ambiguous_names" for v in track["metadata_variants"]) for track in tracks),
            "ignored_entries": ignored, "audio_fetched": False,
            "audio_features_available": False, "listening_history_available": False,
        },
        "collections": collections, "saved_albums": saved_albums, "tracks": tracks,
        "ranked_tracks": ranked, "track_ranking_basis": "Distinct playlist membership, then collection membership; never play counts.",
        "ranked_artists": artists, "artist_ranking_basis": "Distinct track identities, then playlist membership; never listening frequency.",
        "isrc_groups_with_multiple_track_ids": [{"isrc": key, "track_identities": sorted(ids)}
            for key, ids in sorted(isrc_groups.items()) if len(ids) > 1],
        "limitations": [
            "This is playlist/library metadata, not listening history or audio analysis.",
            "No BPM, key, mood, groove, instrumentation, or sound-quality claims are inferred.",
            "Preview URLs are retained as references; no network requests are made.",
            "Different Spotify track IDs may refer to the same recording; ISRC groups are reported separately without changing counts.",
            "Exact duplicate CSV bytes count once per collection kind; reordered or edited exports remain separate.",
            "Artist names are preserved verbatim; multi-artist names are paired only when their comma-separated count matches URI count, not independently verified.",
            "Missing artist URIs produce unresolved credit identities, which may represent more than one artist.",
            "Membership row numbers are one-based physical CSV lines, including the header; multiline records include their end line.",
        ],
    }


def write_profile(profile, output):
    """Publish a complete JSON file atomically, refusing existing destinations."""
    target = Path(output).absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("Output already exists; choose a new profile path")
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".openmine-reference-", suffix=".json", dir=target.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(profile, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        # Atomic no-replace publication on supported local filesystems. Never
        # fall back to replace(), which could overwrite a concurrent writer.
        try:
            os.link(temporary, target)
        except FileExistsError as error:
            raise ValueError("Output was created during import; choose another path") from error
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Local Spotify export ZIP or CSV")
    parser.add_argument("--output", required=True, help="New private JSON profile file")
    args = parser.parse_args()
    try:
        profile = parse_export(args.input)
        write_profile(profile, args.output)
        print(json.dumps({"output": str(Path(args.output).absolute()), "source_sha256": profile["source_sha256"],
                          "coverage": profile["coverage"]}, indent=2))
    except (ValueError, OSError) as error:
        parser.exit(2, "Cannot import Spotify reference: " + str(error) + "\n")


if __name__ == "__main__":
    main()
