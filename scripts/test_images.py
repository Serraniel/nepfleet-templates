# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for images.py's update detection, without a registry:
python3 -I -m unittest discover -s scripts"""
import unittest

from images import beyond_track, newer_build, newer_versions


def latest(tags, tag, repo):
    _, newer = newer_versions(tags, tag, repo)
    return max(newer) if newer else None


class NewerVersions(unittest.TestCase):
    def test_newer_release(self):
        self.assertEqual(latest(["1.2.0", "1.3.1", "1.3.0"], "1.2.0", "library/app"), (1, 3, 1))

    def test_floating_tag_compares_at_its_precision(self):
        self.assertIsNone(latest(["18.7-alpine", "18-alpine"], "18-alpine", "library/postgres"))
        self.assertEqual(latest(["19-alpine", "19.0-alpine"], "18-alpine", "library/postgres"), (19, 0))

    def test_other_suffix_is_another_image(self):
        self.assertIsNone(latest(["2.0.0-debian"], "1.0.0", "library/app"))

    def test_shorter_date_tags_are_skipped(self):
        self.assertIsNone(latest(["2026110213"], "10.11.11", "jellyfin/jellyfin"))

    def test_calendar_tags_beside_semver_are_skipped(self):
        tags = ["v2026.9.24", "v0.23.6", "v0.23.0"]
        self.assertEqual(latest(tags, "v0.23.0", "nousresearch/hermes-agent"), (0, 23, 6))

    def test_calendar_scheme_still_updates_itself(self):
        self.assertEqual(latest(["2026.10.1"], "2026.9.0", "some/calver"), (2026, 10, 1))

    def test_mariadb_reports_long_term_lines_only(self):
        tags = ["12.3", "12.3.4", "13.0.2", "13.1.2", "13.2.0"]
        self.assertIsNone(latest(tags, "12.3", "library/mariadb"))
        self.assertEqual(latest(tags + ["13.3.1", "13.3"], "12.3", "library/mariadb"), (13, 3, 1))
        # Patches of the pinned line are still seen.
        self.assertEqual(latest(tags, "12.3.2", "library/mariadb"), (12, 3, 4))

    def test_long_term_lines_only_for_listed_images(self):
        self.assertEqual(latest(["13.1.2"], "12.3", "library/app"), (13, 1, 2))


class CommitTagged(unittest.TestCase):
    REF = "ghcr.io/umbrella-it-group/metamcp:371b4fe"

    @staticmethod
    def registry(**tags):
        return lambda _registry, _repo, tag: tags[tag.replace("371b4fe", "pinned")]

    def test_latest_is_the_pinned_build(self):
        self.assertFalse(newer_build(self.REF, self.registry(latest="sha256:a", pinned="sha256:a")))

    def test_latest_moved_on(self):
        self.assertTrue(newer_build(self.REF, self.registry(latest="sha256:b", pinned="sha256:a")))

    def test_a_pinned_digest_needs_no_tag(self):
        self.assertFalse(newer_build(self.REF + "@sha256:a", self.registry(latest="sha256:a")))


class BeyondTrack(unittest.TestCase):
    def test_tracks(self):
        self.assertTrue(beyond_track((12, 3), (13, 3), "minor"))
        self.assertFalse(beyond_track((1, 2, 0), (1, 3, 0), "minor"))
        self.assertTrue(beyond_track((1, 2, 0), (1, 3, 0), "patch"))
        self.assertFalse(beyond_track((1,), (9,), "major"))


if __name__ == "__main__":
    unittest.main()
