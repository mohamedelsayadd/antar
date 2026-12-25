import { useEffect, useState } from "react";
import { api, type Decision, type ListName, type Post } from "../api";
import { Button, ButtonLink, Card, ErrorNote, Field, Notice, useAction } from "../fields";
import { Check } from "../form";
import { type Key, useLanguage } from "../i18n";
import { useTask } from "../task";

const TABS: ListName[] = ["waiting", "applied", "link"];
const PAGE_SIZE = 20;

type Props = { waiting: number; tailors: boolean; onDecision: () => void };

export function Dashboard({ waiting, tailors, onDecision }: Props) {
  const { t } = useLanguage();
  const [tab, setTab] = useState<ListName>("waiting");
  const [page, setPage] = useState(1);
  const [list, setList] = useState<{ tab: ListName; items: Post[]; total: number } | null>(null);
  const { error, run } = useAction();

  useEffect(() => {
    let current = true;
    run(async () => {
      const data = await api<{ items: Post[]; total: number }>("GET", `/posts?list=${tab}&page=${page}`);
      if (current) setList({ tab, ...data });
    });
    return () => {
      current = false;
    };
  }, [tab, page]);

  const pages = Math.ceil((list?.total ?? 0) / PAGE_SIZE);
  return (
    <div className="space-y-4">
      <div role="tablist" className="flex flex-wrap gap-2">
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            role="tab"
            aria-selected={tab === name}
            onClick={() => {
              setTab(name);
              setPage(1);
            }}
            className={`rounded-full px-4 py-2 font-medium ${tab === name ? "bg-navy text-white" : "bg-white"}`}
          >
            {t(`tab.${name}`)}
            {name === "waiting" && waiting > 0 && <span className="ms-2 text-gold">{waiting}</span>}
          </button>
        ))}
      </div>
      <ErrorNote error={error} />
      {list?.tab === tab && (
        <>
          {list.items.length === 0 && <Card>{t(`empty.${tab}`)}</Card>}
          {list.items.map((post) =>
            tab !== "waiting" ? (
              <PostCard key={post.key} post={post} list={tab} tailors={tailors} />
            ) : post.approval === "waiting" ? (
              <DraftCard key={post.key} post={post} onDecision={onDecision} />
            ) : (
              <PostCard key={post.key} post={post} list="queued" />
            ),
          )}
          {pages > 1 && (
            <nav className="flex items-center justify-center gap-4">
              <Button look="plain" disabled={page === 1} onClick={() => setPage(page - 1)}>
                {t("page.previous")}
              </Button>
              {t("page.of", { page, pages })}
              <Button look="plain" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                {t("page.next")}
              </Button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}

function Title({ post }: { post: Post }) {
  const { t } = useLanguage();
  const parts = [post.role, post.company].filter(Boolean);
  return <bdi>{parts.length ? parts.join(" @ ") : t("post.by", { author: post.author })}</bdi>;
}

function Line({ label, value }: { label: Key; value: string }) {
  const { t } = useLanguage();
  return (
    <p>
      <span className="text-slate-600">{t(label)}</span> <bdi>{value}</bdi>
    </p>
  );
}

/** Text written by a stranger or the AI, never by Antar's UI. */
function Quote({ text }: { text: string }) {
  return (
    <div dir="auto" className="max-h-72 overflow-auto rounded-lg bg-slate-50 p-3 break-words whitespace-pre-wrap">
      {text}
    </div>
  );
}

function PostLink({ post }: { post: Post }) {
  const { t } = useLanguage();
  if (!post.link.startsWith("https://www.linkedin.com/")) return null;
  return (
    <ButtonLink look="plain" href={post.link}>
      {t("post.open")}
    </ButtonLink>
  );
}

function PostText({ post }: { post: Post }) {
  const { t } = useLanguage();
  return (
    <details>
      <summary className="cursor-pointer font-medium">{t("post.text")}</summary>
      <div className="mt-2">
        <Quote text={post.text} />
      </div>
    </details>
  );
}

const cvAddress = (post: Post) => `/api/posts/${post.key}/cv`;

/** The CV for a job that the user applies to themselves: written on the first click, then kept. */
function JobCv({ post }: { post: Post }) {
  const { t } = useLanguage();
  const [isReady, setIsReady] = useState(post.cv === "tailored");
  return isReady ? (
    <div>
      <ButtonLink look="plain" download href={cvAddress(post)}>
        {t("post.write_cv")}
      </ButtonLink>
    </div>
  ) : (
    <WriteCv post={post} onDone={() => setIsReady(true)} />
  );
}

function WriteCv({ post, onDone }: { post: Post; onDone: () => void }) {
  const { t } = useLanguage();
  const { start, running, busy, error } = useTask(`cv-${post.key}`, `/posts/${post.key}/cv`, () => {
    const link = document.createElement("a");
    link.href = cvAddress(post);
    link.download = "";
    link.click();
    onDone();
  });
  return (
    <div className="space-y-3">
      <Button look="plain" onClick={start} disabled={busy}>
        {t(running ? "action.working" : "post.write_cv")}
      </Button>
      {running && <Notice>{t("post.writing_cv")}</Notice>}
      <ErrorNote error={error} />
    </div>
  );
}

type PostCardProps = { post: Post; list: "applied" | "link" | "queued"; tailors?: boolean };

function PostCard({ post, list, tailors }: PostCardProps) {
  const { t, date, fromCode } = useLanguage();
  if (list === "link") {
    return (
      <Card title={<Title post={post} />}>
        {post.reason && <p dir="auto">{fromCode("reason", post.reason) ?? post.reason}</p>}
        <div className="flex flex-wrap gap-3">
          {/^https?:\/\//i.test(post.apply_url) && <ButtonLink href={post.apply_url}>{t("post.apply")}</ButtonLink>}
          <PostLink post={post} />
        </div>
        {tailors && <JobCv post={post} />}
        <PostText post={post} />
      </Card>
    );
  }
  return (
    <Card title={<Title post={post} />}>
      {list === "queued" && (
        <Notice>{t(post.reason === "daily limit" ? "result.queued_limit" : "result.queued")}</Notice>
      )}
      <Line label="post.to" value={post.to} />
      {post.sent_at && <Line label="post.sent" value={date(post.sent_at)} />}
      <Line label="post.subject" value={post.subject} />
      <Quote text={post.body} />
      <p className="text-sm text-slate-600">{t("post.signature")}</p>
      {list === "applied" && post.cv && (
        <div className="flex flex-wrap items-center gap-3">
          <ButtonLink look="plain" download href={cvAddress(post)}>
            {t("post.sent_cv")}
          </ButtonLink>
          <span className="text-sm text-slate-600">
            {t(post.cv === "tailored" ? "post.sent_tailored" : "post.sent_original")}
          </span>
        </div>
      )}
    </Card>
  );
}

function DraftCard({ post, onDecision }: { post: Post; onDecision: () => void }) {
  const { t, date, fromCode } = useLanguage();
  const [subject, setSubject] = useState(post.subject);
  const [body, setBody] = useState(post.body);
  const [sendsOriginal, setSendsOriginal] = useState(false);
  const [decision, setDecision] = useState<Decision | "rejected" | null>(null);
  const { busy, error, run } = useAction();

  const approve = () =>
    run(async () => {
      const choice = post.cv === "tailored" ? { original_cv: sendsOriginal } : {};
      setDecision(await api<Decision>("POST", `/posts/${post.key}/approve`, { subject, body, ...choice }));
      onDecision();
    });
  const reject = () =>
    run(async () => {
      await api("POST", `/posts/${post.key}/reject`);
      setDecision("rejected");
      onDecision();
    });

  if (decision) {
    return (
      <Card title={<Title post={post} />}>
        <Result decision={decision} />
      </Card>
    );
  }
  return (
    <Card title={<Title post={post} />}>
      <Line label="post.to" value={post.to} />
      {post.reason && <Line label="post.reason" value={post.reason} />}
      <PostText post={post} />
      <PostLink post={post} />
      <Field label={t("post.subject")} value={subject} onChange={(e) => setSubject(e.target.value)} disabled={busy} />
      <Field
        multiline
        label={t("post.body")}
        hint={t("post.signature")}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        disabled={busy}
      />
      {post.cv && (
        <div className="space-y-3">
          {post.cv !== "tailored" && <Notice>{t("post.no_tailored_cv")}</Notice>}
          <ButtonLink look="plain" href={cvAddress(post)}>
            {t("post.view_cv")}
          </ButtonLink>
          {post.cv === "tailored" && (
            <Check label={t("post.original_cv")} checked={sendsOriginal} onChange={setSendsOriginal} />
          )}
        </div>
      )}
      {error?.code === "guard" ? (
        <Notice look="bad">
          <p className="font-medium">{t("guard.title")}</p>
          <ul className="list-disc ps-5">
            {error.problems.map(({ code, value }) => (
              <li key={code}>{fromCode("guard", code, value) ?? t("error.failed")}</li>
            ))}
          </ul>
        </Notice>
      ) : (
        <ErrorNote error={error} />
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={approve} disabled={busy}>
          {t(busy ? "action.working" : "action.approve")}
        </Button>
        <Button look="danger" onClick={reject} disabled={busy}>
          {t("action.reject")}
        </Button>
        {post.expires_at && (
          <span className="text-sm text-slate-600">{t("post.expires", { date: date(post.expires_at) })}</span>
        )}
      </div>
    </Card>
  );
}

function Result({ decision }: { decision: Decision | "rejected" }) {
  const { t, fromCode } = useLanguage();
  if (decision === "rejected") return <Notice>{t("result.rejected")}</Notice>;
  switch (decision.result) {
    case "applied":
      return <Notice look="good">{t("result.applied")}</Notice>;
    case "queued":
      return <Notice>{t(decision.reason === "daily limit" ? "result.queued_limit" : "result.queued")}</Notice>;
    case "failed":
      return <Notice look="warning">{t("result.failed")}</Notice>;
    case "skipped":
      return <Notice look="warning">{fromCode("reason", decision.reason) ?? t("error.failed")}</Notice>;
  }
}
