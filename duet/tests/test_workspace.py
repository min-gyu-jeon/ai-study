import os
import tempfile
import unittest
from pathlib import Path

import workspace


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.outside = Path(temp.name)
        self.root = self.outside / "proj"
        self.root.mkdir()
        (self.root / "a.py").write_text("print(1)\n")
        self.r = str(self.root)

    def test_check_root(self):
        self.assertEqual(workspace.check_root(self.r), str(self.root.resolve()))
        for bad in ("", "/", str(Path.home()), "/etc", "/usr/lib", str(self.root / "missing"),
                    str(workspace.BASE), str(workspace.BASE / "tests")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                workspace.check_root(bad)

    def test_check_root_rejects_hidden_and_home_parents(self):
        hidden = self.outside / ".ssh"
        hidden.mkdir()
        for bad in (str(hidden), str(Path.home().parent), "/root"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                workspace.check_root(bad)

    def test_secret_names_blocked(self):
        for name in ("app.env", "prod.env", "id_ecdsa", "token.txt", "service-account.json", "x.tfstate",
                     "a.p8", "apikey.txt", "api_tokens.json", "vault.kdbx", "kubeconfig"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                workspace.safe_path(self.r, name)
        for name in ("tokenizer.py", "environment.py", "env.py", "main.py"):
            workspace.safe_path(self.r, name)

    def test_binary_extension_not_read(self):
        (self.root / "data.db").write_text("looks like text")
        with self.assertRaises(ValueError):
            workspace.read_file(self.r, "data.db")

    def test_safe_path_rejects_escapes(self):
        os.symlink(self.outside, self.root / "link")
        for bad in ("", "/etc/passwd", "../x", "a/../../x", "a//b", "./a.py", ".env", "src/.git/config",
                    "my_secret.txt", "server.key", "link/x", "a\\b"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                workspace.safe_path(self.r, bad)
        self.assertEqual(workspace.safe_path(self.r, "src/new.py"), self.root.resolve() / "src/new.py")

    def test_list_files_skips_hidden_binary_and_links(self):
        for name in ("src/b.py", "node_modules/x.js", ".git/HEAD", "img.png", ".env", "__pycache__/a.pyc"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
        os.symlink(self.root / "a.py", self.root / "alias.py")
        self.assertEqual(workspace.list_files(self.r), ["a.py", "src/b.py"])

    def test_read_file(self):
        self.assertEqual(workspace.read_file(self.r, "a.py"), "print(1)\n")
        self.assertIsNone(workspace.read_file(self.r, "none.py"))
        (self.root / "bin.dat").write_bytes(b"a\0b")
        (self.root / "latin.txt").write_bytes(b"\xff\xfe")
        (self.root / "big.txt").write_text("x" * (workspace.MAX_FILE_BYTES + 1))
        for name in ("bin.dat", "latin.txt", "big.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                workspace.read_file(self.r, name)

    def test_write_create_update_delete(self):
        workspace.write_file(self.r, "src/new.py", None, "x = 1\n")
        self.assertEqual((self.root / "src/new.py").read_text(), "x = 1\n")
        os.chmod(self.root / "a.py", 0o640)
        workspace.write_file(self.r, "a.py", "print(1)\n", "print(2)\n")
        self.assertEqual((self.root / "a.py").read_text(), "print(2)\n")
        self.assertEqual((self.root / "a.py").stat().st_mode & 0o777, 0o640)
        workspace.write_file(self.r, "src/new.py", "x = 1\n", None)
        self.assertFalse((self.root / "src/new.py").exists())
        self.assertEqual([p.name for p in self.root.rglob(".duet-*")], [])

    def test_write_detects_external_change(self):
        with self.assertRaisesRegex(ValueError, "외부 변경"):
            workspace.write_file(self.r, "a.py", "old\n", "new\n")
        with self.assertRaisesRegex(ValueError, "외부 변경"):
            workspace.write_file(self.r, "a.py", None, "new\n")
        self.assertEqual((self.root / "a.py").read_text(), "print(1)\n")

    def test_write_rejects_bad_content(self):
        for content in ("a\0b", "x" * (workspace.MAX_FILE_BYTES + 1), 5):
            with self.subTest(content=str(content)[:10]), self.assertRaises(ValueError):
                workspace.write_file(self.r, "c.py", None, content)
        self.assertFalse((self.root / "c.py").exists())


class CreateProjectTest(unittest.TestCase):
    def test_create_project(self):
        with tempfile.TemporaryDirectory() as temp:
            root = workspace.create_project(temp, " 할 일 app ")
            self.assertEqual(Path(root), Path(temp).resolve() / "할 일 app")
            self.assertEqual(workspace.create_project(temp, "할 일 app"), root)  # 빈 폴더는 다시 쓸 수 있다.
            (Path(root) / ".env").write_text("x")
            with self.assertRaisesRegex(ValueError, "이미 내용이 있는"):
                workspace.create_project(temp, "할 일 app")
            for name in ("", "../x", "a/b", ".hidden", "-x", "a\0", "x.", None):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    workspace.create_project(temp, name)
            with self.assertRaisesRegex(ValueError, "위치를 찾을 수 없"):
                workspace.create_project(temp + "/none", "a")
        with self.assertRaisesRegex(ValueError, "시스템 폴더"):
            workspace.create_project("/etc", "duet-test")
        with self.assertRaisesRegex(ValueError, "Duet 설치 폴더"):
            workspace.create_project(str(workspace.BASE), "app")


if __name__ == "__main__":
    unittest.main()
