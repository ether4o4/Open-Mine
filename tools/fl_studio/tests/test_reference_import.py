"""Synthetic fixtures only: never commit the user's export or track choices."""

import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference_import
from reference_import import parse_export, write_profile


HEADERS = ["Track URI", "Track Name", "Artist URI(s)", "Artist Name(s)",
           "Album URI", "Album Name", "Album Artist URI(s)", "Album Artist Name(s)",
           "Album Release Date", "Album Image URL", "Disc Number", "Track Number",
           "Track Duration (ms)", "Track Preview URL", "Explicit", "Popularity", "ISRC",
           "Added By", "Added At"]
ALBUM_HEADERS = ["Album URI", "Album Name", "Album Artist URI(s)", "Album Artist Name(s)", "Total Tracks"]


def track(number, **changes):
    row = {"Track URI": "spotify:track:synthetic%s" % number, "Track Name": "Synthetic Track %s" % number,
           "Artist URI(s)": "spotify:artist:example", "Artist Name(s)": "Example Artist",
           "Album URI": "spotify:album:example", "Album Name": "Example Album",
           "Album Artist URI(s)": "spotify:artist:example", "Album Artist Name(s)": "Example Artist",
           "Album Release Date": "2024-01-01", "Album Image URL": "", "Disc Number": "1", "Track Number": "1",
           "Track Duration (ms)": "180000", "Track Preview URL": "https://example.invalid/preview.mp3",
           "Explicit": "false", "Popularity": "50", "ISRC": "TESTISRC%s" % number,
           "Added By": "spotify:user:private-account-do-not-copy", "Added At": "2026-01-01T00:00:00Z"}
    row.update(changes)
    return row


def csv_bytes(rows, headers=HEADERS):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


class ReferenceImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def make_zip(self, members):
        path = self.root / "reference.zip"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in members:
                info = zipfile.ZipInfo(name)
                # Preserve hostile separators verbatim in this fixture;
                # ZipInfo's Windows constructor normally normalizes them.
                info.filename = name
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
        return path

    def test_provenance_duplicate_playlists_and_library_counts(self):
        duplicate = csv_bytes([track(1), track(1), track(2)])
        albums = csv_bytes([dict(zip(ALBUM_HEADERS, ["spotify:album:a", "Album A", "spotify:artist:a", "Artist A", "12"]))], ALBUM_HEADERS)
        path = self.make_zip([("a.csv", duplicate), ("b.csv", duplicate),
            ("c.csv", csv_bytes([track(1), track(3)])), ("liked.csv", csv_bytes([track(1)])),
            ("empty.csv", csv_bytes([])), ("saved_albums.csv", albums)])
        profile = parse_export(path)
        coverage = profile["coverage"]
        self.assertEqual(profile["source_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(profile["source_filename"], "reference.zip")
        self.assertEqual(coverage["raw_track_rows"], 9)
        self.assertEqual(coverage["unique_track_identities"], 3)
        self.assertEqual(coverage["duplicate_collection_files"], 1)
        self.assertEqual(coverage["saved_album_rows"], 1)
        self.assertEqual(coverage["playlist_counting_groups"], 3)
        summaries = {item["filename"]: item for item in profile["collections"]}
        self.assertEqual(summaries["b.csv"]["duplicate_of"], "a.csv")
        self.assertEqual(summaries["a.csv"]["repeated_track_rows"], 1)
        self.assertEqual(summaries["empty.csv"]["unique_track_count"], 0)
        first = next(item for item in profile["tracks"] if item["track_uri"] == track(1)["Track URI"])
        self.assertEqual(len(first["memberships"]), 6)
        self.assertEqual(first["distinct_playlist_count"], 2)
        self.assertEqual(first["distinct_collection_count"], 3)
        self.assertEqual([item["csv_row_number"] for item in first["memberships"] if item["filename"] == "a.csv"], [2, 3])
        self.assertEqual(profile["ranked_artists"][0]["unique_track_count"], 3)
        self.assertEqual(profile["ranked_tracks"][0]["identity"], first["identity"])
        self.assertNotIn("private-account-do-not-copy", json.dumps(profile))
        self.assertNotIn("Added By", json.dumps(profile))
        self.assertNotIn(str(self.root), json.dumps(profile))
        self.assertFalse(coverage["audio_fetched"])
        self.assertFalse(coverage["audio_features_available"])
        self.assertFalse(coverage["listening_history_available"])

    def test_artist_commas_preserved_and_ambiguous_multi_credits_not_guessed(self):
        one = track(1, **{"Artist Name(s)": "Example, Incorporated"})
        many = track(2, **{"Artist URI(s)": "spotify:artist:first,spotify:artist:second",
                         "Artist Name(s)": "Artist, With Comma, Second Artist"})
        matched = track(3, **{"Artist URI(s)": "spotify:artist:first,spotify:artist:second",
                            "Artist Name(s)": "First Artist, Second Artist"})
        profile = parse_export(self.make_zip([("a.csv", csv_bytes([one, many, matched]))]))
        tracks = {item["track_name"]: item for item in profile["tracks"]}
        self.assertEqual(tracks[one["Track Name"]]["artists"][0]["name"], "Example, Incorporated")
        ambiguous = tracks[many["Track Name"]]
        self.assertEqual(ambiguous["artist_names_raw"], many["Artist Name(s)"])
        self.assertEqual(ambiguous["artist_name_mapping"], "ambiguous_names")
        self.assertTrue(all(item["name"] is None for item in ambiguous["artists"]))
        self.assertEqual([item["name"] for item in tracks[matched["Track Name"]]["artists"]], ["First Artist", "Second Artist"])

    def test_missing_uris_use_explicit_metadata_and_unresolved_credit_identities(self):
        row = track(1, **{"Track URI": "", "Artist URI(s)": "", "Artist Name(s)": "Unresolved, Credit"})
        profile = parse_export(self.make_zip([("a.csv", csv_bytes([row, row]))]))
        self.assertEqual(profile["coverage"]["metadata_fallback_identities"], 1)
        self.assertEqual(profile["tracks"][0]["identity_kind"], "metadata_fallback")
        self.assertEqual(profile["ranked_artists"][0]["identity_kind"], "unresolved_credit")

    def test_same_isrc_does_not_merge_distinct_track_ids(self):
        profile = parse_export(self.make_zip([("a.csv", csv_bytes([track(1), track(2, ISRC="TESTISRC1")]))]))
        self.assertEqual(profile["coverage"]["unique_track_identities"], 2)
        self.assertEqual(len(profile["isrc_groups_with_multiple_track_ids"]), 1)
        self.assertEqual(len(profile["isrc_groups_with_multiple_track_ids"][0]["track_identities"]), 2)

    def test_metadata_variants_keep_their_own_row_provenance(self):
        profile = parse_export(self.make_zip([("a.csv", csv_bytes([track(1)])),
            ("b.csv", csv_bytes([track(1, **{"Track Name": "Alternate title", "Track Preview URL": ""})]))]))
        item = profile["tracks"][0]
        self.assertEqual(len(item["metadata_variants"]), 2)
        self.assertNotEqual(item["memberships"][0]["metadata_sha256"], item["memberships"][1]["metadata_sha256"])
        self.assertEqual(profile["coverage"]["tracks_with_preview_urls"], 1)

    def test_utf8_bom_and_multiline_row_numbers(self):
        path = self.root / "a.csv"
        path.write_bytes(b"\xef\xbb\xbf" + csv_bytes([track(1, **{"Track Name": "Two\nLines"}), track(2)]))
        profile = parse_export(path)
        first, second = profile["tracks"]
        self.assertEqual(first["memberships"][0]["csv_row_number"], 2)
        self.assertEqual(first["memberships"][0]["csv_end_row_number"], 3)
        self.assertEqual(second["memberships"][0]["csv_row_number"], 4)

    def test_bad_headers_rows_utf8_and_zip_paths_are_rejected(self):
        invalid = [b"", b"Track URI,Track URI\nx,x\n", b"name,artist\na,b\n",
                   b"\xff", csv_bytes([track(1)]) + b"one,short,row\n",
                   csv_bytes([track(1)]) + b'"unterminated',
                   csv_bytes([track(1, **{"Track Duration (ms)": "NaN"})])]
        for number, content in enumerate(invalid):
            with self.subTest(case=number):
                path = self.root / "bad.csv"
                path.write_bytes(content)
                with self.assertRaises(ValueError):
                    parse_export(path)
        for name in ("../escape.csv", "/absolute.csv", "C:/drive.csv", "folder\\bad.csv"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    parse_export(self.make_zip([(name, csv_bytes([track(1)]))]))
        self.assertFalse((self.root.parent / "escape.csv").exists())

    def test_empty_and_saved_album_only_exports_are_classified_by_header(self):
        profile = parse_export(self.make_zip([("empty.csv", csv_bytes([])),
            ("saved_albums.csv", csv_bytes([], ALBUM_HEADERS)), ("readme.txt", b"ignored")]))
        self.assertEqual(profile["coverage"]["unique_track_identities"], 0)
        self.assertEqual(profile["coverage"]["track_collection_files"], 1)
        self.assertEqual(profile["coverage"]["saved_album_files"], 1)
        self.assertEqual(profile["coverage"]["ignored_entries"], ["readme.txt"])

    def test_resource_limits_fail_before_writing_output(self):
        path = self.make_zip([("a.csv", csv_bytes([track(1), track(2)]))])
        for constant, maximum in (("MAX_SOURCE_BYTES", 1), ("MAX_CSV_BYTES", 1),
                                  ("MAX_TOTAL_CSV_BYTES", 1), ("MAX_ZIP_ENTRIES", 0),
                                  ("MAX_ROWS_PER_FILE", 1), ("MAX_TOTAL_ROWS", 1),
                                  ("MAX_FIELD_CHARS", 4), ("MAX_COLUMNS", 2)):
            with self.subTest(limit=constant), mock.patch.object(reference_import, constant, maximum):
                with self.assertRaises(ValueError):
                    parse_export(path)

    def test_atomic_output_refuses_overwrite_and_cleans_temporary_files(self):
        profile = parse_export(self.make_zip([("a.csv", csv_bytes([track(1)]))]))
        target = self.root / "private" / "profile.json"
        write_profile(profile, target)
        original = target.read_bytes()
        self.assertEqual(json.loads(original), profile)
        with self.assertRaises(ValueError):
            write_profile({}, target)
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(list(target.parent.glob(".openmine-reference-*")), [])

    def test_atomic_output_does_not_replace_concurrent_writer(self):
        target = self.root / "profile.json"

        def race(_source, destination):
            Path(destination).write_text("other writer", encoding="utf-8")
            raise FileExistsError("already exists")

        with mock.patch.object(reference_import.os, "link", side_effect=race):
            with self.assertRaises(ValueError):
                write_profile({"test": True}, target)
        self.assertEqual(target.read_text(encoding="utf-8"), "other writer")
        self.assertEqual(list(self.root.glob(".openmine-reference-*")), [])

    def test_cli_writes_profile_and_refuses_to_overwrite_it(self):
        source = self.make_zip([("playlist.csv", csv_bytes([track(1)]))])
        target = self.root / "profile.json"
        command = [sys.executable, str(Path(reference_import.__file__)),
                   "--input", str(source), "--output", str(target)]
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run(command, capture_output=True, text=True, env=environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["coverage"]["unique_track_identities"], 1)
        original = target.read_bytes()
        repeated = subprocess.run(command, capture_output=True, text=True, env=environment)
        self.assertEqual(repeated.returncode, 2)
        self.assertIn("Output already exists", repeated.stderr)
        self.assertEqual(target.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
