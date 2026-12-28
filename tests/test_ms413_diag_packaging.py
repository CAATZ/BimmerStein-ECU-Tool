"""Recorder compatibility contract."""

import unittest
from unittest.mock import patch as mock_patch

import ms413_diag
from engines.patcher import patch_ms41


class CurrentRecorderCompatibilityTest(unittest.TestCase):
    def test_v33_timing_builds_have_distinct_fingerprints_and_matched_launch(self):
        patches = patch_ms41.load_patches()
        for ignition in ("ignition_cut_v33_r1", "ignition_cut_v33"):
            for launch in (None, "launch_control_v30_r1", "launch_control_v30"):
                with self.subTest(ignition=ignition, launch=launch):
                    image = bytearray(b"\xff" * 0x40000)
                    for pid, field in ((launch or "launch_control_v30", "data" if launch else "expect"),
                                       (ignition, "data")):
                        patch = patches[pid]
                        for edit in (*patch["edits"], *patch.get("match_anchors", ())):
                            data = bytes.fromhex(edit[field])
                            image[edit["off"]:edit["off"] + len(data)] = data

                    class ImageDS2:
                        def read_mem(self, address, length):
                            return bytes(image[(address + index) ^ 0x4000] for index in range(length))

                    probes = ms413_diag._patch_probe_snapshot(ImageDS2())
                    self.assertEqual(ms413_diag._runtime_revision(probes), "V33")
                    self.assertEqual(ms413_diag._ignition_fingerprint(probes, "V33", None),
                                     ms413_diag._edits_sha256(patches[ignition]))
                    self.assertEqual(ms413_diag._standalone_cut(probes, "V33"), launch is None)
                    mixed = bool(launch and ignition not in patches[launch]["requires"])
                    self.assertEqual(bool(ms413_diag._required_probe_failures(probes)), mixed)

    def test_recorder_requires_revision_aware_catalog(self):
        with mock_patch.object(ms413_diag, "_HAS_V21_HOOK_CHECKS", False):
            with self.assertRaisesRegex(RuntimeError, "updated V21 patch catalog"):
                ms413_diag._patch_probe_snapshot(None)

    def test_each_v21_build_is_identified_with_and_without_launch(self):
        patches = patch_ms41.load_patches()
        launch = patches["launch_control_v20"]
        builds = [name for name, patch in patches.items()
                  if patch["target"] == "MS41.3" and name.startswith("ignition_cut_v21")]
        self.assertIn("ignition_cut_v21_r9", builds)
        self.assertEqual(len(builds), len({ms413_diag._V21_EDITS_SHA256[b] for b in builds}))
        for build in builds:
            for with_launch in (False, True):
                with self.subTest(build=build, with_launch=with_launch):
                    image = bytearray(b"\xff" * 0x40000)
                    for patch, field in ((launch, "data" if with_launch else "expect"),
                                         (patches[build], "data")):
                        for edit in (*patch["edits"], *patch.get("match_anchors", ())):
                            data = bytes.fromhex(edit[field])
                            image[edit["off"]:edit["off"] + len(data)] = data

                    class ImageDS2:
                        def read_mem(self, address, length):
                            return bytes(image[(address + index) ^ 0x4000] for index in range(length))

                    probes = ms413_diag._patch_probe_snapshot(ImageDS2())
                    self.assertEqual(ms413_diag._v21_build(probes), build)
                    self.assertEqual(ms413_diag._runtime_revision(probes), "V21")
                    self.assertEqual(ms413_diag._standalone_cut(probes, "V21"), not with_launch)
                    self.assertEqual(ms413_diag._required_probe_failures(probes), [])
                    if build in ("ignition_cut_v21_r6", "ignition_cut_v21_r8", "ignition_cut_v21_r9"):
                        current = patches["ignition_cut_v21"]
                        if build.endswith("_r6"):
                            site = current["cave"]["fixed_ipw"]["cam_group_sites"][-1] ^ 0x4000
                            size = 40
                        elif build.endswith("_r8"):
                            site = current["cave"]["cc6_dispatch"]["rpm_publication_hook"] ^ 0x4000
                            size = 4
                        else:
                            gap = next(e for e in current["edits"] if e.get("name") == "cc15_recovered_gap")
                            site, size = gap["off"], len(bytes.fromhex(gap["data"]))
                        original = image[site:site + size]
                        for edit in current["edits"]:
                            off = edit["off"]
                            data = bytes.fromhex(edit["data"])
                            start, end = max(site, off), min(site + size, off + len(data))
                            if start < end:
                                image[start:end] = data[start - off:end - off]
                        self.assertNotEqual(image[site:site + size], original)
                        hybrid = ms413_diag._patch_probe_snapshot(ImageDS2())
                        self.assertIsNone(ms413_diag._runtime_revision(hybrid))
                        self.assertTrue(ms413_diag._required_probe_failures(hybrid))
                        image[site:site + size] = original
                    edit = patches[build]["edits"][0]
                    image[edit["off"]] ^= 1
                    damaged = ms413_diag._patch_probe_snapshot(ImageDS2())
                    self.assertIsNone(ms413_diag._v21_build(damaged))
                    self.assertTrue(ms413_diag._required_probe_failures(damaged))

    def test_recorder_accepts_current_ms413_patch_pairs(self):
        patches = patch_ms41.load_patches()
        launch, = [patch for patch in patches.values()
                   if patch["id"].startswith("launch_control_") and patch.get("target") == "MS41.3"
                   and not patch.get("deprecated")]
        ignitions = [patch for patch in patches.values()
                     if patch["id"].startswith("ignition_cut_") and patch.get("target") == "MS41.3"
                     and not patch.get("deprecated")]
        self.assertEqual({"ignition_cut_v33"}, {patch["id"] for patch in ignitions})
        self.assertEqual("launch_control_v30", launch["id"])
        supported = {pid for default in launch["requires"]
                     for pid in patch_ms41.installable_requirements(launch, default, patches)}
        for ignition in ignitions:
            with self.subTest(ignition=ignition["id"]):
                self.assertIn(ignition["id"], supported)
                self.check_recorded_pair(ignition, launch)
        self.check_recorded_pair(patches["ignition_cut_v32"], patches["launch_control_v29"])
        self.check_recorded_pair(patches["ignition_cut_v31"], patches["launch_control_v28"])
        self.check_recorded_pair(patches["ignition_cut_v30"], patches["launch_control_v27"])
        self.check_recorded_pair(patches["ignition_cut_v29"], patches["launch_control_v26"])
        self.check_recorded_pair(patches["ignition_cut_v28"], patches["launch_control_v25"])
        self.check_recorded_pair(patches["ignition_cut_v27"], patches["launch_control_v25"])
        self.check_recorded_pair(patches["ignition_cut_v27"], patches["launch_control_v24"])
        self.check_recorded_pair(patches["ignition_cut_v26"], patches["launch_control_v23"])
        self.check_recorded_pair(patches["ignition_cut_v25"], patches["launch_control_v22"])
        launch = patches["launch_control_v20"]
        self.check_recorded_pair(patches["ignition_cut_v24"], launch)
        self.check_recorded_pair(patches["ignition_cut_v23"], launch)
        self.check_recorded_pair(patches["ignition_cut_v22"], launch)

    def check_recorded_pair(self, ignition, launch):
        # Exact descriptor payloads suffice for probe admission; no private ROM
        # fixture, firmware execution or ECU connection is needed by this gate.
        image = bytearray(b"\xff" * 0x40000)
        for patch in (ignition, launch):
            for edit in (*patch["edits"], *patch.get("match_anchors", ())):
                data = bytes.fromhex(edit["data"])
                image[edit["off"]:edit["off"] + len(data)] = data

        class ImageDS2:
            def read_mem(self, address, length):
                return bytes(image[(address + index) ^ 0x4000]
                             for index in range(length))

        probes = ms413_diag._patch_probe_snapshot(ImageDS2())
        self.assertEqual(ms413_diag._runtime_revision(probes), ignition["version"])
        self.assertEqual(ms413_diag._required_probe_failures(probes), [])
        for patch in (ignition, launch):
            names = [name for name in probes if name.startswith(patch["id"] + "_")]
            self.assertTrue(names, patch["id"])
            for name in names:
                with self.subTest(probe=name):
                    self.assertTrue(probes[name]["matches"])
                    probes[name]["matches"] = False
                    self.assertTrue(ms413_diag._required_probe_failures(probes))
                    probes[name]["matches"] = True


if __name__ == "__main__":
    unittest.main()
