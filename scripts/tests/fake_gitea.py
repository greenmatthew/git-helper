#!/usr/bin/env python3
"""A fake Gitea for the release scripts' tests, on a real HTTP server: test_arch_registry.py runs
scripts/arch-registry against it, test_release_page.py scripts/release-page, and test_release.py
the whole of scripts/release --upload.

Copied from insomniac's scripts/tests/fake_gitea.py (its task 0004), itself ripcord's (its tasks
18, 39 and 40), itself Clipper's adapted; only the names differ. Two parts of one Gitea:

**The repository's releases**, as Gitea v28.3.0 answers them (scripts/release-page
lists the calls), under /api/v1/repos/<REPO> with the release job's own token, TOKEN: the list
paged, at most 50 to a page, never a bare tag; a release by its tag (404 when it has none); a page
made for a tag that has one already answered 409; a PATCH that keeps every field it is not sent
(or is sent empty); a file uploaded as multipart and listed with its name and size; a file
deleted. The repository itself answers with its `private`, and a call with no token 404 while it
is private, as Gitea hides a private repository from whoever may not read it (`public`).

**The org PACKAGES_OWNER's Arch registry**, as Gitea answers it (scripts/arch-registry
lists the calls), with PACKAGES_TOKEN only: a package PUT is read for its .PKGINFO (400 without
one), stored as name-pkgver-arch.pkg.tar.gz (409 when that name, version and architecture is
there in any compression) and served back by GET. Its owner (`owner`, a private organization
unless a test says otherwise) is listed with each of its packages by GET /api/v1/packages/<owner>,
and its key, repository.key, answers a call with no token 200 when the owner is public and 401
otherwise. For pruning: a package's versions, paged, at most 50 to a page
(/api/v1/packages/<owner>/arch/<name>), a version's files (.../<version>/files), and DELETE
/api/packages/<owner>/arch/<repository>/<name>/<version>/<architecture>, 204, or 404 when that
file is not there, as DeletePackageVersion answers.

It records every request with its User-Agent, refuses a call without the right token, and fails
calls on demand, as Cloudflare in front of it does (`fail`, `refuse`), matching paths after the
prefix of the part they call: /api/v1/repos/<REPO> or /api/packages/<owner>/arch.
"""

import io
import json
import re
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

TOKEN = "synthetic-job-token"  # the release job's own: the releases take it, the registry does not
REPO = "owner/git-helper-rs"
PREFIX = f"/api/v1/repos/{REPO}"
PACKAGES_TOKEN = "synthetic-packages-token"
PACKAGES_OWNER = "pkgs"
ARCH_PREFIX = f"/api/packages/{PACKAGES_OWNER}/arch"
PACKAGES_LIST = "/api/v1/packages"
# A stored file's name: name-pkgver-pkgrel-arch.pkg.tar.ext, the version being pkgver-pkgrel.
STORED = re.compile(r"(?P<name>.+)-(?P<version>[^-]+-[^-]+)-(?P<arch>[^-]+)\.pkg\.tar\.\w+")
KEY =b"-----BEGIN PGP PUBLIC KEY BLOCK-----\nsynthetic\n-----END PGP PUBLIC KEY BLOCK-----\n"


class FakeGitea:
    def __init__(self):
        self.requests = []  # (method, path, user agent)
        self.refuse = []  # (method, path regex, status): calls answered with that error
        self.failing = []  # see fail()
        self.releases = {}  # id -> {"id", "tag_name", "name", "body", "assets": [...]}
        self.next_id = 1
        self.uploads = {}  # asset id -> bytes
        self.next_asset = 5000
        self.public = False  # whether the repository answers whoever has not signed in
        self.arch = {}  # (repository, architecture) -> {file name: bytes}
        # The registry's owner as Gitea lists it with a package (services/convert/user.go).
        self.owner = {"login": PACKAGES_OWNER, "type": "Organization", "visibility": "private"}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _answer(self, status, body=None):
                raw = isinstance(body, bytes)
                data = body if raw else b"" if body is None else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type",
                                 "application/octet-stream" if raw else "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _handle(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                fake.requests.append((method, self.path, self.headers.get("User-Agent")))
                url = urlsplit(self.path)
                signed = self.headers.get("Authorization") is not None
                if url.path == PREFIX or url.path.startswith(f"{PREFIX}/"):
                    prefix, token, route = PREFIX, TOKEN, fake.route
                    if not signed:
                        # Gitea hides a private repository from whoever has not signed in.
                        if fake.public and method == "GET":
                            return self._answer(*route(method, url.path[len(PREFIX):],
                                                       parse_qs(url.query), body, self.headers))
                        return self._answer(404, {"message": "not found"})
                elif url.path.startswith(f"{ARCH_PREFIX}/"):
                    prefix, token, route = ARCH_PREFIX, PACKAGES_TOKEN, fake.arch_route
                    if method == "GET" and url.path == f"{ARCH_PREFIX}/repository.key" and not signed:
                        # Whoever has not signed in reads a public owner's registry only.
                        if fake.owner["visibility"] == "public":
                            return self._answer(200, KEY)
                        return self._answer(401, {"message": "Unauthorized"})
                elif url.path.startswith(f"{PACKAGES_LIST}/"):
                    prefix, token, route = PACKAGES_LIST, PACKAGES_TOKEN, fake.packages_route
                else:
                    return self._answer(404, {"message": "not found"})
                if self.headers.get("Authorization") != f"token {token}":
                    return self._answer(401, {"message": "token is required"})
                path = url.path[len(prefix):]
                for failing in fake.failing:
                    if (failing["times"] > 0 and failing["method"] == method
                            and re.fullmatch(failing["pattern"], path)):
                        failing["times"] -= 1
                        if failing["stored"]:  # Gitea did it; the answer never got back
                            route(method, path, parse_qs(url.query), body, self.headers)
                        if failing["status"] == 0:
                            self.close_connection = True
                            return  # no answer: the client sees the connection closed
                        return self._answer(failing["status"], {"message": "failed"})
                for refused_method, pattern, status in fake.refuse:
                    if refused_method == method and re.fullmatch(pattern, path):
                        return self._answer(status, {"message": "refused by the test"})
                status, answer = route(method, path, parse_qs(url.query), body, self.headers)
                self._answer(status, answer)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def do_PATCH(self):
                self._handle("PATCH")

            def do_PUT(self):
                self._handle("PUT")

            def do_DELETE(self):
                self._handle("DELETE")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        # A short poll: shutdown() waits for the loop to look, half a second by default.
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02},
                         daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def fail(self, method, pattern, status, times=1, stored=False):
        """The next TIMES calls of METHOD on a path matching PATTERN answer STATUS (0: the
        connection closed with no answer), having done what they asked first when STORED: as when
        Cloudflare stops waiting for Gitea (524) and Gitea finishes all the same."""
        self.failing.append({"method": method, "pattern": pattern, "status": status,
                             "times": times, "stored": stored})

    # --- the releases ---------------------------------------------------------------------------

    def asset(self, release, name, size):
        """An attachment as Gitea answers it (modules/structs/attachment.go)."""
        self.next_asset += 1
        uuid = f"00000000-0000-4000-8000-{self.next_asset:012d}"
        return {"id": self.next_asset, "name": name, "size": size, "download_count": 0,
                "created_at": "2026-11-16T12:00:00Z", "uuid": uuid,
                "browser_download_url": f"{self.url}/{REPO}/releases/download/"
                                        f"{release['tag_name']}/{name}"}

    def add(self, tag, assets=(), body="", name=None):
        """A page made before the test runs: ASSETS are (name, bytes) pairs."""
        release = {"id": self.next_id, "tag_name": tag, "name": name or tag, "body": body,
                   "assets": []}
        for file_name, content in assets:
            asset = self.asset(release, file_name, len(content))
            self.uploads[asset["id"]] = content
            release["assets"].append(asset)
        self.releases[self.next_id] = release
        self.next_id += 1
        return release

    def page(self, tag):
        [found] = [r for r in self.releases.values() if r["tag_name"] == tag]
        return found

    def tags(self):
        return sorted(r["tag_name"] for r in self.releases.values())

    def made(self):
        """The tags of the pages made through POST /releases, in the order they were made."""
        return [r["tag_name"] for r in sorted(self.releases.values(), key=lambda r: r["id"])
                if r.get("posted")]

    def files(self, tag):
        """{name: bytes} of every file on TAG's page; a name twice is a list of both."""
        found = {}
        for asset in self.page(tag)["assets"]:
            content = self.uploads[asset["id"]]
            if asset["name"] in found:
                held = found[asset["name"]]
                found[asset["name"]] = (held if isinstance(held, list) else [held]) + [content]
            else:
                found[asset["name"]] = content
        return found

    def writes(self):
        """The calls on the releases that could change something: every one but a GET."""
        return [r for r in self.requests if r[0] != "GET" and r[1].startswith(PREFIX)]

    def uploaded(self):
        """The upload calls made, failed ones included."""
        return [r for r in self.requests if r[0] == "POST" and "/assets" in r[1]]

    def route(self, method, path, query, body, headers):
        """The repository's calls, PATH after /api/v1/repos/<REPO> (routers/api/v1/repo)."""
        if method == "GET" and path == "":
            return 200, {"id": 1, "full_name": REPO, "name": REPO.split("/")[1],
                         "private": not self.public}
        if method == "GET" and path == "/releases":
            # Newest first; Gitea orders by the tag's commit date, which the tests' ids follow.
            every = sorted(self.releases.values(), key=lambda r: r["id"], reverse=True)
            limit, page = int(query["limit"][0]), int(query["page"][0])
            limit = min(limit, 50)  # [api] MAX_RESPONSE_ITEMS
            return 200, every[(page - 1) * limit:page * limit]
        if method == "GET" and (m := re.fullmatch(r"/releases/tags/(.+)", path)):
            found = [r for r in self.releases.values() if r["tag_name"] == m.group(1)]
            return (200, found[0]) if found else (404, {"message": "not found"})
        if method == "POST" and path == "/releases":
            fields = json.loads(body)
            if fields["tag_name"] in self.tags():
                return 409, {"message": "Release is has no Tag"}  # Gitea's words for "has a page"
            release = self.add(fields["tag_name"])
            release.update(name=fields["name"], body=fields["body"], posted=True)
            return 201, release
        if (m := re.fullmatch(r"/releases/(\d+)", path)) and int(m.group(1)) in self.releases:
            release = self.releases[int(m.group(1))]
            if method == "PATCH":
                # EditRelease: a field left out or empty is kept as it was.
                fields = json.loads(body)
                for key in ("name", "body"):
                    if fields.get(key):
                        release[key] = fields[key]
                return 200, release
        if method == "GET" and (m := re.fullmatch(r"/releases/(\d+)/assets", path)):
            release = self.releases.get(int(m.group(1)))
            return (200, release["assets"]) if release else (404, {"message": "not found"})
        if method == "POST" and (m := re.fullmatch(r"/releases/(\d+)/assets", path)):
            release = self.releases[int(m.group(1))]
            boundary = headers["Content-Type"].split("boundary=")[1].encode()
            part = body.split(b"--" + boundary)[1]
            content = part.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
            asset = self.asset(release, query["name"][0], len(content))
            self.uploads[asset["id"]] = content
            release["assets"].append(asset)
            return 201, asset
        if method == "DELETE" and (m := re.fullmatch(r"/releases/(\d+)/assets/(\d+)", path)):
            release = self.releases[int(m.group(1))]
            if not any(a["id"] == int(m.group(2)) for a in release["assets"]):
                return 404, {"message": "not found"}
            release["assets"] = [a for a in release["assets"] if a["id"] != int(m.group(2))]
            return 204, None
        return 404, {"message": f"no route {method} {path}"}

    # --- the Arch registry ----------------------------------------------------------------------

    def packages(self, repository=PACKAGES_OWNER, architecture="x86_64"):
        """The files the Arch registry holds in REPOSITORY for ARCHITECTURE, by name."""
        return self.arch.get((repository, architecture), {})

    def puts(self):
        return [r for r in self.requests if r[0] == "PUT"]

    def unlisted(self):
        """The DELETE calls made on the Arch registry, failed ones included."""
        return [r for r in self.requests if r[0] == "DELETE" and r[1].startswith(ARCH_PREFIX)]

    def hold(self, *versions, name="git-helper", architecture="x86_64"):
        """The registry holding NAME's VERSIONS (pkgver-pkgrel), each its own bytes, as if
        uploaded before the test."""
        files = self.arch.setdefault((PACKAGES_OWNER, architecture), {})
        for version in versions:
            files[f"{name}-{version}-{architecture}.pkg.tar.gz"] = f"{name} {version}".encode()

    def held(self, name="git-helper"):
        """The versions of NAME the registry holds, sorted."""
        return sorted({m["version"] for files in self.arch.values() for f in files
                       if (m := STORED.fullmatch(f)) and m["name"] == name})

    def arch_route(self, method, path, query, body, headers):
        """The Arch registry's calls, PATH after /api/packages/<owner>/arch (arch.go)."""
        if method == "PUT" and (m := re.fullmatch(r"/([^/]+)", path)):
            try:
                with tarfile.open(fileobj=io.BytesIO(body), mode="r:*") as package:
                    member = next((e for e in package.getmembers()
                                   if e.isfile() and e.name == ".PKGINFO"), None)
                    if member is None:
                        return 400, {"message": ".PKGINFO file is missing"}
                    text = package.extractfile(member).read().decode()
            except tarfile.TarError:
                return 400, {"message": "unsupported package container format"}
            fields = dict(line.split(" = ", 1) for line in text.splitlines()
                          if " = " in line and not line.startswith("#"))
            stem = f"{fields['pkgname']}-{fields['pkgver']}-{fields['arch']}"
            files = self.arch.setdefault((m.group(1), fields["arch"]), {})
            if any(name.startswith(f"{stem}.pkg.tar.") for name in files):
                return 409, {"message": "package file already exists"}
            files[f"{stem}.pkg.tar.gz"] = body
            return 201, None
        if method == "GET" and path == "/repository.key":
            return 200, KEY
        if method == "GET" and (m := re.fullmatch(r"/([^/]+)/([^/]+)/([^/]+)", path)):
            found = self.arch.get((m.group(1), m.group(2)), {}).get(m.group(3))
            return (200, found) if found is not None else (404, {"message": "not found"})
        if method == "DELETE" and (m := re.fullmatch(r"/([^/]+)/([^/]+)/([^/]+)/([^/]+)", path)):
            # DeletePackageVersion: the one file of that version in that repository and
            # architecture, whatever its compression.
            repository, name, version, architecture = m.groups()
            files = self.arch.get((repository, architecture), {})
            stem = f"{name}-{version}-{architecture}.pkg.tar."
            found = [f for f in files if f.startswith(stem)]
            if len(found) != 1:
                return 404, {"message": "package does not exist"}
            del files[found[0]]
            return 204, None
        return 404, {"message": f"no route {method} {path}"}

    def stored(self):
        """(repository, architecture, file name, its match) for every file the owner holds."""
        return [(repository, architecture, f, m)
                for (repository, architecture), files in sorted(self.arch.items())
                for f in sorted(files) if (m := STORED.fullmatch(f))]

    def packages_route(self, method, path, query, body, headers):
        """The owner's packages (routers/api/v1/packages/package.go): GET
        /api/v1/packages/<owner>?type=arch, each with the owner, at most `limit` of them; a
        package's versions, paged; a version's files."""
        limit = min(int(query.get("limit", ["50"])[0]), 50)  # [api] MAX_RESPONSE_ITEMS
        if method == "GET" and path == f"/{PACKAGES_OWNER}":
            listed = [{"owner": dict(self.owner), "type": "arch", "name": STORED.fullmatch(name)["name"]}
                      for (repository, _), files in sorted(self.arch.items())
                      if repository == PACKAGES_OWNER for name in sorted(files)]
            return 200, listed[:limit]
        if method == "GET" and (m := re.fullmatch(rf"/{PACKAGES_OWNER}/arch/([^/]+)", path)):
            versions = []
            for _, _, _, found in reversed(self.stored()):
                if found["name"] == m.group(1) and found["version"] not in versions:
                    versions.append(found["version"])
            page = int(query.get("page", ["1"])[0])
            return 200, [{"owner": dict(self.owner), "type": "arch", "name": m.group(1),
                          "version": version}
                         for version in versions[(page - 1) * limit:page * limit]]
        if method == "GET" and (m := re.fullmatch(rf"/{PACKAGES_OWNER}/arch/([^/]+)/([^/]+)/files",
                                                  path)):
            files = [{"id": n, "name": f, "size": len(self.arch[(repository, architecture)][f])}
                     for n, (repository, architecture, f, found) in enumerate(self.stored())
                     if found["name"] == m.group(1) and found["version"] == m.group(2)]
            return (200, files) if files else (404, {"message": "package does not exist"})
        return 404, {"message": f"no route {method} {path}"}
