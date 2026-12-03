import assert from "node:assert/strict";
import { pbkdf2Sync, randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import test from "node:test";
import worker from "./worker.mjs";

const site = "https://entity.livinginacat.world";
const clientIP = "192.0.2.10";

function fixture(t) {
  const db = new DatabaseSync(":memory:");
  t.after(() => db.close());
  db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf8"));
  const env = {
    LOGIN_LIMIT: { limit: () => ({ success: true }) },
    SESSIONS: {
      prepare(sql) {
        const statement = db.prepare(sql);
        return {
          bind(...values) {
            return {
              first: () => statement.get(...values),
              run: () => statement.run(...values),
            };
          },
        };
      },
      batch: statements => statements.map(statement => statement.run()),
    },
  };
  function addAccount(username) {
    const password = randomBytes(20).toString("hex");
    const salt = randomBytes(16);
    const verifier = pbkdf2Sync(password, salt, 100000, 32, "sha256");
    db.prepare("INSERT INTO operator(username,salt,verifier) VALUES(?,?,?)")
      .run(username, salt.toString("hex"), verifier.toString("hex"));
    return password;
  }
  const fetch = (path, options) => worker.fetch(new Request(site + path, options), env);
  const login = (username, password, next = "/tareas") => fetch("/auth/login?next=" + encodeURIComponent(next), {
    method: "POST", headers: { Origin: site, "CF-Connecting-IP": clientIP },
    body: new URLSearchParams({ username, password }),
  });
  return { addAccount, env, fetch, login };
}

test("both operators keep separate sessions with the same access and phone sessions remain restricted", async t => {
  const { addAccount, fetch, login } = fixture(t);
  const firstPassword = addAccount("first");
  const first = await login(" first ", firstPassword);
  assert.equal(first.status, 303);
  const firstCookie = first.headers.get("Set-Cookie").split(";")[0];
  const secondPassword = addAccount("second");
  const second = await login("second", secondPassword);
  assert.equal(second.status, 303);
  const secondCookie = second.headers.get("Set-Cookie").split(";")[0];
  assert.notEqual(firstCookie, secondCookie);
  const access = cookie => fetch("/tareas", { headers: { Cookie: cookie } });
  for (const cookie of [firstCookie, secondCookie]) assert.equal((await access(cookie)).status, 200);

  const phone = await login("second", secondPassword, "/iphone");
  assert.equal(phone.status, 303);
  const phoneCookie = phone.headers.get("Set-Cookie").split(";")[0];
  assert.equal((await access(phoneCookie)).status, 403);
  assert.equal((await fetch("/atajos", { headers: { Cookie: phoneCookie } })).status, 200);
  const logout = await fetch("/auth/logout", { method: "POST", headers: { Origin: site, Cookie: secondCookie } });
  assert.equal(logout.status, 303);
  assert.equal((await access(secondCookie)).status, 303);
  assert.equal((await access(firstCookie)).status, 200);
  assert.equal((await fetch("/atajos", { headers: { Cookie: phoneCookie } })).status, 200);
});

test("an unpowered arm shows the training notice on sign-in in either language", async t => {
  const { env, fetch } = fixture(t);
  let reads = 0;
  env.RELAY_KEY = "test-relay";
  env.ALFONSITO = { fetch(url, options) {
    ++reads;
    assert.equal(url, "http://127.0.0.1:8052/entity/state");
    assert.deepEqual(options.headers, {"X-Entity-Relay": env.RELAY_KEY});
    return Response.json({hardware:{arm:false}, last:{title:"private task title"}});
  }};
  for (const [lang, title] of [["es", /Alfonsito está entrenando/], ["en", /Alfonsito is training/]]) {
    const response = await fetch("/?lang=" + lang);
    assert.equal(response.status, 200);
    const body = await response.text();
    assert.match(body, title);
    assert.match(body, /src="\/ui\/alfonsito-training\.webp"/);
    assert.doesNotMatch(body, /private task title|test-relay/);
  }
  assert.equal(reads, 1);
});

test("unknown names, changed case and credentials from the other operator fail identically", async t => {
  const { addAccount, login } = fixture(t);
  const firstPassword = addAccount("first");
  const secondPassword = addAccount("second");
  const attempts = [["first", secondPassword], ["second", firstPassword], ["missing", firstPassword], ["SECOND", secondPassword]];
  let failure;
  for (const [username, password] of attempts) {
    const response = await login(username, password);
    assert.equal(response.status, 401);
    assert.equal(response.headers.get("Set-Cookie"), null);
    const page = await response.text();
    failure ??= page;
    assert.equal(page, failure);
  }
});

test("an unconfigured database and the per-IP rate limit keep their existing responses", async t => {
  const { env, login } = fixture(t);
  assert.equal((await login("first", "")).status, 503);
  env.LOGIN_LIMIT.limit = ({ key }) => {
    assert.equal(key, clientIP);
    return { success: false };
  };
  for (const username of ["first", "second"]) {
    const denied = await login(username, "");
    assert.equal(denied.status, 429);
    assert.equal(denied.headers.get("Set-Cookie"), null);
  }
});
