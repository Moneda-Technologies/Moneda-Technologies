"""Release gates/transport integrity. No Docker, SSH, app or DB execution."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location("moneda_release",ROOT/"scripts/release.py")
release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)
SHA="a"*40

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for name in release.FILES:(self.root/name).write_text("isolated fixture")
    def manifest(self):
        with patch.object(release.subprocess,"check_output",return_value="sha256:"+"b"*64):
            return release.manifest(self.root,SHA)
    def test_full_commit_only(self):
        for value in ("main","HEAD","abc","A"*40,"a"*39,"$(bad)",None):
            with self.subTest(value=value),self.assertRaises(ValueError):release.sha(value)
        self.assertEqual(release.sha(SHA),SHA)
    def test_current_mongo_gate_blocks_release(self):
        path=self.root/'gates.json'
        path.write_text(json.dumps({'schema_version':1,'gates':{k:{'status':'NOT_VERIFIED','evidence':None} for k in release.GATES}}))
        with self.assertRaisesRegex(ValueError,"not verified"):
            release.gates(path)
    def test_gate_requires_real_evidence_path_not_checkbox(self):
        path=self.root/"gates.json"
        data={"schema_version":1,"gates":{k:{"status":"PASS","evidence":"missing.md"} for k in release.GATES}}
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):release.gates(path)
        for value in data['gates'].values():value['evidence']='../escape.md'
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):release.gates(path)
    def test_manifest_verifies_exact_source_and_bytes(self):
        self.manifest()
        self.assertEqual(release.verify(self.root,SHA)['source_sha'],SHA)
        with self.assertRaises(ValueError):release.verify(self.root,'c'*40)
    def test_each_transferred_file_tamper_is_rejected(self):
        for name in release.FILES:
            with self.subTest(name=name):
                self.manifest();path=self.root/name;original=path.read_bytes()
                path.write_bytes(original+b'tampered')
                with self.assertRaises(ValueError):release.verify(self.root,SHA)
                path.write_bytes(original)
    def test_unexpected_manifest_path_and_wrong_image_rejected(self):
        data=self.manifest();data['files']['../outside']='bad'
        (self.root/'manifest.json').write_text(json.dumps(data))
        with self.assertRaises(ValueError):release.verify(self.root,SHA)
        data=self.manifest();data['images']['backend']['tag']='latest'
        (self.root/'manifest.json').write_text(json.dumps(data))
        with self.assertRaises(ValueError):release.verify(self.root,SHA)
    def test_manual_workflow_has_no_automatic_deployment_path(self):
        # Structural guard alongside actionlint/PyYAML checks; no workflow execution.
        text=(ROOT/'.github/workflows/deploy.yml').read_text()
        self.assertIn('workflow_dispatch:',text)
        self.assertNotIn('  push:',text);self.assertNotIn('  pull_request:',text)
        self.assertIn('environment: production',text)
        self.assertIn('cancel-in-progress: false',text)
        self.assertIn('needs: [validate, release-gates]',text)
        self.assertIn("vars.PRODUCTION_DEPLOYMENT_ENABLED == 'true'",text)
    def test_server_path_never_builds_or_resolves_branch(self):
        text=(ROOT/'deploy.sh').read_text()
        for unsafe in ('git fetch','git reset','compose build','origin/main'):
            self.assertNotIn(unsafe,text)
        self.assertIn('--no-build --pull never --no-deps',text)
        self.assertIn('flock -n',text)
        self.assertIn('previous-images.json',text)

if __name__=='__main__':unittest.main()
