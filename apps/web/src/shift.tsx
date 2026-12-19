import { createRoot } from "react-dom/client";
import {
  useState,
  useEffect,
  useRef,
  createContext,
  useContext,
  type SyntheticEvent,
} from "react";
import QRCode from "qrcode";
import { prepareZXingModule, readBarcodes } from "zxing-wasm/reader";
import {
  acknowledged,
  backoff,
  merge,
  overdue,
  receiptMatches,
  requestId,
  type Visit,
} from "./handoff.mts";
import { translate, type Key } from "./words.mts";
declare const READER: string;
prepareZXingModule({
  overrides: {
    wasmBinary: Uint8Array.from(atob(READER), (c) => c.charCodeAt(0)).buffer,
  },
});
type Role = "desk" | "dispatch" | "relay" | "control";
type Login = {
  role: Role;
  secret: string;
  site: string;
  shift: string;
  team: string;
  scope: string;
};
type Pass = { ticket: string; ref: string; passCode: string };
type Local = {
  walk_in_available: boolean;
  delivery: string;
  lastContact?: number;
  arrivedAt?: number;
  configured: boolean;
  synced?: boolean;
};
const language = createContext((k: Key) => translate(k, false));
const time = (seconds: number | null | undefined) =>
  seconds
    ? new Date(seconds * 1000).toLocaleTimeString([], { hour12: false })
    : "";
class Notice extends Error {
  key: Key;
  constructor(key: Key) {
    super(key);
    this.key = key;
  }
}
function message(e: unknown, fallback: Key): Key {
  return e instanceof Notice ? e.key : fallback;
}
async function post<T>(
  secret: string,
  path: string,
  data: object = {},
): Promise<T> {
  const r = await fetch("/" + path, {
    method: "POST",
    cache: "no-store",
    redirect: "error",
    credentials: "omit",
    headers: {
      authorization: "Bearer " + secret,
      "content-type": "application/json",
    },
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(10000),
  });
  const value: unknown = await r.json();
  if (!r.ok) {
    if (r.status === 403) throw new Notice("denied");
    if (r.status === 409) throw new Notice("taken");
    if (r.status === 404) throw new Notice("missing");
    if (value === "signing_pending") throw new Notice("signing");
    throw new Error();
  }
  return value as T;
}
function Code({ value, label }: { value: string; label: string }) {
  const [image, set] = useState("");
  useEffect(() => {
    let current = true;
    void QRCode.toDataURL(value, {
      margin: 5,
      scale: 10,
      errorCorrectionLevel: "M",
    })
      .then((url) => {
        if (current) set(url);
      })
      .catch(() => {
        if (current) set("");
      });
    return () => {
      current = false;
    };
  }, [value]);
  return image ? <img className="qr" src={image} alt={label} /> : <progress />;
}
function Scanner({ accept }: { accept: (code: string) => void }) {
  const t = useContext(language);
  const video = useRef<HTMLVideoElement>(null);
  const revision = useRef(0);
  const [live, setLive] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState<Key>();
  const stream = useRef<MediaStream | null>(null);
  function stop() {
    revision.current++;
    stream.current?.getTracks().forEach((track) => {
      track.stop();
    });
    stream.current = null;
    setLive(false);
  }
  useEffect(() => {
    window.addEventListener("pagehide", stop);
    return () => {
      window.removeEventListener("pagehide", stop);
      stop();
    };
  }, []);
  async function start() {
    stop();
    setError(undefined);
    const id = revision.current;
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      if (!video.current || id !== revision.current) {
        media.getTracks().forEach((track) => {
          track.stop();
        });
        return;
      }
      stream.current = media;
      video.current.srcObject = media;
      setLive(true);
      await video.current.play();
    } catch {
      if (id === revision.current) {
        stop();
        setError("blocked");
      }
    }
  }
  async function read(source: HTMLVideoElement | File) {
    const id = ++revision.current;
    try {
      if (source instanceof File && source.size > 12000000) throw new Error();
      const frame = await createImageBitmap(source);
      const canvas = document.createElement("canvas");
      const scale = Math.min(1, 1800 / Math.max(frame.width, frame.height));
      canvas.width = Math.round(frame.width * scale);
      canvas.height = Math.round(frame.height * scale);
      const c = canvas.getContext("2d");
      if (!c) {
        frame.close();
        throw new Error();
      }
      c.drawImage(frame, 0, 0, canvas.width, canvas.height);
      frame.close();
      const codes = await readBarcodes(
        c.getImageData(0, 0, canvas.width, canvas.height),
        { formats: ["QRCode"], maxNumberOfSymbols: 2, tryHarder: true },
      );
      if (id !== revision.current) return;
      if (codes.length !== 1 || !codes[0]) throw new Error();
      stop();
      accept(new TextDecoder().decode(codes[0].bytes));
    } catch {
      if (id === revision.current) setError("unreadable");
    }
  }
  return (
    <div className="scanner">
      <video muted playsInline hidden={!live} ref={video} />
      <div className="row">
        {live ? (
          <>
            <button
              onClick={() => {
                if (video.current) void read(video.current);
              }}
            >
              {t("capture")}
            </button>
            <button className="alt" onClick={stop}>
              {t("cancel")}
            </button>
          </>
        ) : (
          <button onClick={() => void start()}>{t("camera")}</button>
        )}
        <label className="upload">
          {t("photo")}
          <input
            type="file"
            accept="image/*"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) {
                stop();
                void read(f);
              }
            }}
          />
        </label>
      </div>
      {error && <p role="alert">{t(error)}</p>}
      <details>
        <summary>{t("paste")}</summary>
        <textarea
          aria-label={t("paste")}
          maxLength={512}
          spellCheck={false}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
          }}
        />
        <button
          disabled={!text}
          onClick={() => {
            stop();
            accept(text.trim());
          }}
        >
          {t("check")}
        </button>
      </details>
    </div>
  );
}
function Phone({ user: u }: { user: Login }) {
  const t = useContext(language);
  const [pass, setPass] = useState<Pass>();
  const [receipt, setReceipt] = useState("");
  const [ack, setAck] = useState(0);
  const [notice, setNotice] = useState<Key>();
  const [busy, setBusy] = useState(false);
  const gate = useRef(false);
  const dispatch = u.role === "dispatch";
  const [resuming] = useState(() => {
    try {
      return sessionStorage.getItem("ember.request." + u.scope) !== null;
    } catch {
      return false;
    }
  });
  async function run() {
    if (gate.current) return;
    gate.current = true;
    setBusy(true);
    setNotice(undefined);
    try {
      if (pass) {
        const ctx = { ...u, ticket: pass.ticket };
        if (!receiptMatches(receipt, ctx)) throw new Notice("invalid");
        const result = await post<unknown>(u.secret, "receipts", { receipt });
        if (!acknowledged(result, ctx)) throw new Notice("uncertain");
        setAck(result.arrivedAt);
        setReceipt("");
      } else {
        const data = dispatch
          ? {
              requestId: requestId(u.scope, sessionStorage),
              site: u.site,
              shift: u.shift,
              slot: "R1",
            }
          : {};
        const result = await post<Pass>(
          u.secret,
          dispatch ? "claims" : "team-pass",
          data,
        );
        if (!result.passCode || !result.ref || !result.ticket)
          throw new Error();
        setPass(result);
      }
    } catch (e) {
      setNotice(message(e, pass ? "uncertain" : "lost"));
    } finally {
      gate.current = false;
      setBusy(false);
    }
  }
  return (
    <main className="phone">
      <section>
        <small>
          {t("team")} {u.team} · R1
        </small>
        <h1>
          {t(ack ? "confirmed" : pass ? "pass" : dispatch ? "claim" : "load")}
        </h1>
        {pass ? (
          <>
            <strong>
              {t("reference")} {pass.ref}
            </strong>
            {ack ? (
              <p>{time(ack)}</p>
            ) : (
              <>
                <Code value={pass.passCode} label="P1" />
                <p>{t("passOnly")}</p>
              </>
            )}
          </>
        ) : (
          <button disabled={busy} onClick={() => void run()}>
            {t(
              busy
                ? "working"
                : dispatch
                  ? notice || resuming
                    ? "again"
                    : "claim"
                  : "load",
            )}
          </button>
        )}
      </section>
      {pass && !ack && !dispatch && (
        <section>
          <h2>{t("scan")}</h2>
          {receipt ? (
            <div className="row">
              <button disabled={busy} onClick={() => void run()}>
                {t(busy ? "working" : "send")}
              </button>
              <button
                disabled={busy}
                className="alt"
                onClick={() => {
                  setReceipt("");
                  setNotice(undefined);
                }}
              >
                {t("cancel")}
              </button>
            </div>
          ) : (
            <Scanner
              accept={(code) => {
                if (receiptMatches(code, { ...u, ticket: pass.ticket })) {
                  setNotice(undefined);
                  setReceipt(code);
                } else setNotice("invalid");
              }}
            />
          )}
        </section>
      )}
      {notice && (
        <p className="notice" role="alert">
          {t(notice)}
        </p>
      )}
    </main>
  );
}

type Review = { state: string; context?: string[]; receipt?: string };
function Desk({ user: u }: { user: Login }) {
  const t = useContext(language);
  const [local, setLocal] = useState<Local>();
  const [preview, setPreview] = useState<Review>();
  const [code, setCode] = useState("");
  const [notice, setNotice] = useState<Key>();
  const [busy, setBusy] = useState(false);
  const [offline, setOffline] = useState(false);
  const gate = useRef(false);
  const revision = useRef(0);
  const cancel = useRef<HTMLButtonElement>(null);
  async function refresh() {
    const n = ++revision.current;
    try {
      const data = await post<Local>(u.secret, "desk/availability");
      if (n === revision.current) {
        setLocal(data);
        setOffline(false);
      }
    } catch (e) {
      if (n === revision.current) {
        setOffline(true);
        setNotice(message(e, "localError"));
      }
    }
  }
  useEffect(() => {
    void refresh();
    const id = setInterval(() => void refresh(), 12000);
    return () => {
      clearInterval(id);
    };
  }, []);
  useEffect(() => {
    if (preview && !busy) cancel.current?.focus();
  }, [preview, busy]);
  function clear() {
    setCode("");
    setPreview(undefined);
    setNotice(undefined);
  }
  async function act(
    op: "preview" | "confirm" | "walk-in" | "retry",
    value = "",
  ) {
    if (gate.current) return;
    if (op === "walk-in" && !window.confirm(t("ask"))) return;
    gate.current = true;
    setBusy(true);
    setNotice(undefined);
    try {
      const r = await post<Review>(u.secret, "desk/" + op, {
        code: value,
        confirm: op === "preview" ? null : op,
      });
      if (op === "preview" || op === "confirm") {
        if (r.state === "review" || r.state === "contact_control") {
          clear();
          setNotice(r.state === "review" ? "review" : "conflict");
        } else {
          setCode(value);
          setPreview(r);
        }
      }
    } catch (e) {
      setNotice(message(e, "localError"));
    } finally {
      await refresh();
      gate.current = false;
      setBusy(false);
    }
  }
  useEffect(() => {
    function dismiss(event: KeyboardEvent) {
      if (preview && !busy && event.key === "Escape") clear();
    }
    document.addEventListener("keydown", dismiss);
    return () => {
      document.removeEventListener("keydown", dismiss);
    };
  }, [preview, busy]);
  const delivery: Record<string, Key> = {
    pending: "pending",
    review: "bad",
    session: "auth",
    confirmed: "confirmed",
    throttled: "throttle",
    transport: "wait",
    unavailable: "wait",
  };
  return (
    <main className="columns">
      <aside>
        <section>
          <small>{t("desk")}</small>
          <h2>{t(offline ? "localError" : local ? "local" : "working")}</h2>
          <p>
            {t("wan")} · {time(local?.lastContact) || t("unknown")}
          </p>
          {local && local.delivery !== "none" && (
            <>
              <p role="status">
                {t(delivery[local.delivery] ?? "pending")}{" "}
                {time(local.arrivedAt)}
              </p>
              {local.delivery === "confirmed" && !local.synced && (
                <p>{t("sync")}</p>
              )}
              {local.configured && !local.synced && (
                <button
                  disabled={busy || offline}
                  className="alt"
                  onClick={() => void act("retry")}
                >
                  {t("retry")}
                </button>
              )}
            </>
          )}
        </section>
        <section>
          <small>W1</small>
          <h2>{t("walk")}</h2>
          {local && !offline && (
            <p>{t(local.walk_in_available ? "available" : "occupied")}</p>
          )}
          <button
            className="alt"
            disabled={busy || offline || !local?.walk_in_available || !!preview}
            onClick={() => void act("walk-in")}
          >
            {t("walk")}
          </button>
        </section>
      </aside>
      <section>
        <small>R1</small>
        <h1>
          {t(
            preview
              ? preview.state === "already_recorded" ||
                preview.state === "existing"
                ? "duplicate"
                : preview.receipt
                  ? local?.delivery === "confirmed"
                    ? "confirmed"
                    : "pending"
                  : "preview"
              : "rescue",
          )}
        </h1>
        {preview ? (
          <>
            <p>{preview.context?.join(" · ")}</p>
            {preview.receipt ? (
              <>
                <Code label="A1" value={preview.receipt} />
                <p>
                  {t(local?.delivery === "confirmed" ? "confirmed" : "pending")}
                </p>
              </>
            ) : (
              <button
                disabled={busy || offline}
                onClick={() => void act("confirm", code)}
              >
                {t(preview.state === "ready" ? "confirm" : "recover")}
              </button>
            )}
            <button
              ref={cancel}
              disabled={busy}
              className="alt"
              onClick={clear}
            >
              {t(preview.receipt ? "hide" : "cancel")}
            </button>
          </>
        ) : (
          !busy &&
          !offline &&
          local && <Scanner accept={(value) => void act("preview", value)} />
        )}
        {busy && <p>{t("working")}</p>}
        {notice && <p role="alert">{t(notice)}</p>}
      </section>
    </main>
  );
}
function Control({ user: u }: { user: Login }) {
  const t = useContext(language);
  const [rows, set] = useState<Visit[]>([]);
  const [last, setLast] = useState(0);
  const [stale, mark] = useState<Key>();
  const [interval, change] = useState(15);
  const [number, setNumber] = useState("");
  const [retry, force] = useState(0);
  useEffect(() => {
    let live = true,
      failures = 0,
      timer = 0;
    async function poll() {
      try {
        const next = await post<Visit[]>(u.secret, "timeline");
        if (!live) return;
        if (!Array.isArray(next)) throw new Error();
        set((old) => merge(old, next));
        mark(undefined);
        setLast(Date.now() / 1000);
        failures = 0;
      } catch (e) {
        if (!live) return;
        failures++;
        mark(message(e, "stale"));
        if (e instanceof Notice && e.key === "denied") return;
      }
      timer = window.setTimeout(() => void poll(), backoff(failures));
    }
    void poll();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [u.secret, retry]);
  return (
    <main>
      <section>
        <small>{t("control")}</small>
        <h1>{t("timeline")}</h1>
        <div className="row">
          <span>
            {t("refresh")} · {time(last) || t("unknown")}
          </span>
          <button
            className="alt"
            onClick={() => {
              force((v) => v + 1);
            }}
          >
            {t("recheck")}
          </button>
        </div>
        {stale && <p role="alert">{t(stale)}</p>}
        <div className="row">
          <label>
            {t("remind")}
            <input
              type="number"
              min={1}
              max={1440}
              value={interval}
              onChange={(e) => {
                change(Math.max(1, Math.min(1440, Number(e.target.value))));
              }}
            />
          </label>
          <label>
            {t("phone")}
            <input
              type="tel"
              placeholder="+91 …"
              value={number}
              onChange={(e) => {
                setNumber(e.target.value);
              }}
            />
          </label>
        </div>
      </section>
      {last > 0 && !rows.length && <p>{t("empty")}</p>}
      {rows.map((r) => (
        <section key={r.ref}>
          <small>
            {t("team")} {r.team} · {r.ref}
          </small>
          <h2>
            {t(
              r.arrived !== null
                ? "confirmed"
                : r.issued === null
                  ? "signing"
                  : "awaiting",
            )}
          </h2>
          <div className="events">
            {(["requested", "issued", "arrival"] as const).map((k, i) => (
              <div key={k}>
                <span>{t(k)}</span>
                <strong>
                  {time([r.created, r.issued, r.arrived][i]) || t("unknown")}
                </strong>
              </div>
            ))}
          </div>
          <p>
            {t("contact")} · {time(r.lastContact) || t("unknown")}{" "}
            {!r.fresh && t("deskStale")}
          </p>
          {overdue(r, interval) && <p className="notice">{t("due")}</p>}
          {r.arrived === null &&
            (/^\+?\d{6,15}$/.test(number) ? (
              <a href={"tel:" + number}>{t("call")}</a>
            ) : (
              <p>
                {t("call")} · {t("phone")}
              </p>
            ))}
        </section>
      ))}
    </main>
  );
}
const deskMode = document.documentElement.dataset.mode === "desk";
function App() {
  const [hi, switchTo] = useState(false);
  const t = (key: Key) => translate(key, hi);
  const [user, login] = useState<Login>();
  const [role, choose] = useState<Role>(deskMode ? "desk" : "dispatch");
  const [error, report] = useState<Key>();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    document.documentElement.lang = hi ? "hi" : "en";
  }, [hi]);
  useEffect(() => {
    const logout = () => {
      login(undefined);
    };
    window.addEventListener("pagehide", logout);
    return () => {
      window.removeEventListener("pagehide", logout);
    };
  }, []);
  async function enter(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const raw = new FormData(event.currentTarget).get("secret");
    if (typeof raw !== "string") return;
    const secret = raw.trim();
    setBusy(true);
    report(undefined);
    try {
      const session = await post<Login>(
        secret,
        deskMode ? "desk/availability" : "session",
        deskMode ? {} : { role },
      );
      login({ ...session, secret, role });
    } catch (e) {
      report(message(e, deskMode ? "localError" : "lost"));
    } finally {
      setBusy(false);
    }
  }
  return (
    <language.Provider value={t}>
      <header>
        <strong>
          <i />
          Ember Relay
        </strong>
        <div className="row">
          <button
            className="alt"
            onClick={() => {
              switchTo((v) => !v);
            }}
          >
            {hi ? "English" : "हिन्दी"}
          </button>
          {user && (
            <button
              className="alt"
              onClick={() => {
                login(undefined);
              }}
            >
              {t("leave")}
            </button>
          )}
        </div>
      </header>
      {hi && (
        <div className="banner">हिन्दी अनुवाद की समीक्षा बाकी है · Hindi draft</div>
      )}
      {user ? (
        <>
          <div className="context">
            {t(role)} · {user.site} / {user.shift}
          </div>
          {role === "desk" ? (
            <Desk user={user} />
          ) : role === "control" ? (
            <Control user={user} />
          ) : (
            <Phone user={user} />
          )}
        </>
      ) : (
        <main className="phone">
          <section>
            <small>{deskMode ? t("desk") : t("session")}</small>
            <h1>{t("enter")}</h1>
            <form onSubmit={(e) => void enter(e)}>
              {!deskMode && (
                <label>
                  {t("role")}
                  <select
                    disabled={busy}
                    value={role}
                    onChange={(e) => {
                      choose(e.target.value as Role);
                    }}
                  >
                    {(["dispatch", "relay", "control"] as const).map((r) => (
                      <option key={r} value={r}>
                        {t(r)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label>
                {t("session")}
                <input
                  required
                  type="password"
                  name="secret"
                  autoComplete="off"
                />
              </label>
              <button disabled={busy}>{t(busy ? "working" : "enter")}</button>
            </form>
            {error && <p role="alert">{t(error)}</p>}
          </section>
        </main>
      )}
    </language.Provider>
  );
}
const root = document.getElementById("app");
if (!root) throw new Error("Missing root");
createRoot(root).render(<App />);
