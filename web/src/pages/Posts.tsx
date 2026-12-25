import { type ReactNode, useEffect, useState } from "react";
import { api, type Decision, type ListName, type Post } from "../api";
import { Button, ButtonLink, Card, ErrorNote, Field, Notice, useAction } from "../fields";
import { Check } from "../form";
import { type Key, useLanguage } from "../i18n";
import { Icon } from "../icons";
import { useTask } from "../task";
import { Badge, EmptyState, PageHeader, Skeleton } from "../ui";

const PAGE_SIZE = 20;

type Props = { list: ListName; tailors: boolean; onDecision: () => void; children?: ReactNode };

/** One of the three lists. The children stand between the title and the posts. */
export function Posts({ list, tailors, onDecision, children }: Props) {
  const { t } = useLanguage();
  const [page, setPage] = useState(1);
  const [data, setData] = useState<{ items: Post[]; total: number } | null>(null);
  const { error, run } = useAction();

  useEffect(() => {
    let current = true;
    run(async () => {
      const loaded = await api<{ items: Post[]; total: number }>("GET", `/posts?list=${list}&page=${page}`);
      if (current) setData(loaded);
    });
    return () => {
      current = false;
    };
  }, [page]);

  const pages = Math.ceil((data?.total ?? 0) / PAGE_SIZE);
  return (
    <>
      <PageHeader title={t(`tab.${list}`)} text={t(`list.${list}`)} />
      {children}
      <ErrorNote error={error} />
      {!data && !error && <Skeleton />}
      {data?.items.length === 0 && <EmptyState icon={list} text={t(`empty.${list}`)} />}
      {data?.items.map((post) =>
        list !== "waiting" ? (
          <PostCard key={post.key} post={post} list={list} tailors={tailors} />
        ) : post.approval === "waiting" ? (
          <DraftCard key={post.key} post={post} onDecision={onDecision} />
        ) : (
          <PostCard key={post.key} post={post} list="queued" />
        ),
      )}
      {pages > 1 && (
        <nav aria-label={t("page.label")} className="flex items-center justify-center gap-4 text-sm">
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
  );
}

/** The role above the company, or else who wrote the post. */
function useHeading(post: Post): { title: ReactNode; note?: ReactNode } {
  const { t } = useLanguage();
  const [title, note] = [post.role, post.company].filter(Boolean);
  if (!title) return { title: <bdi>{t("post.by", { author: post.author })}</bdi> };
  return { title: <bdi>{title}</bdi>, note: note && <bdi>{note}</bdi> };
}

/** Rows of a label and a value. */
function Facts({ children }: { children: ReactNode }) {
  return <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">{children}</dl>;
}

function Fact({ label, value }: { label: Key; value: string }) {
  const { t } = useLanguage();
  return (
    <>
      <dt className="text-muted">{t(label)}</dt>
      <dd className="min-w-0 break-words">
        <bdi>{value}</bdi>
      </dd>
    </>
  );
}

/** Text written by a stranger or the AI, never by Antar's UI. */
function Quote({ text }: { text: string }) {
  return (
    <div
      dir="auto"
      className="max-h-96 overflow-auto rounded-lg bg-subtle p-4 text-sm leading-relaxed break-words whitespace-pre-wrap"
    >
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
    <details className="group">
      <summary className="inline-flex list-none items-center gap-1.5 rounded-sm text-sm font-medium text-link [&::-webkit-details-marker]:hidden">
        <Icon name="forward" className="size-4 transition-transform group-open:rotate-90 rtl:group-open:-rotate-90" />
        {t("post.text")}
      </summary>
      <div className="mt-3">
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
    <ButtonLink look="plain" download href={cvAddress(post)}>
      {t("post.write_cv")}
    </ButtonLink>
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
    <>
      <Button look="plain" onClick={start} disabled={busy}>
        {t(running ? "action.working" : "post.write_cv")}
        <Icon name="download" className="size-4" />
      </Button>
      {(running || error) && (
        <div className="basis-full">
          {running && <Notice>{t("post.writing_cv")}</Notice>}
          <ErrorNote error={error} />
        </div>
      )}
    </>
  );
}

type PostCardProps = { post: Post; list: "applied" | "link" | "queued"; tailors?: boolean };

function PostCard({ post, list, tailors }: PostCardProps) {
  const { t, date, fromCode } = useLanguage();
  const heading = useHeading(post);
  if (list === "link") {
    return (
      <Card {...heading}>
        {post.reason && (
          <p dir="auto" className="text-sm">
            {fromCode("reason", post.reason) ?? post.reason}
          </p>
        )}
        <PostText post={post} />
        <div className="flex flex-wrap gap-3">
          {/^https?:\/\//i.test(post.apply_url) && <ButtonLink href={post.apply_url}>{t("post.apply")}</ButtonLink>}
          <PostLink post={post} />
          {tailors && <JobCv post={post} />}
        </div>
      </Card>
    );
  }
  const sent = post.sent_at && (
    <Badge look="good" icon="check">
      {t("post.sent", { date: date(post.sent_at) })}
    </Badge>
  );
  return (
    <Card {...heading} aside={sent}>
      {list === "queued" && (
        <Notice>{t(post.reason === "daily limit" ? "result.queued_limit" : "result.queued")}</Notice>
      )}
      <Facts>
        <Fact label="post.to" value={post.to} />
        <Fact label="post.subject" value={post.subject} />
      </Facts>
      <div className="space-y-2">
        <Quote text={post.body} />
        <p className="text-sm text-muted">{t("post.signature")}</p>
      </div>
      {list === "applied" && post.cv && (
        <div className="flex flex-wrap items-center gap-3">
          <ButtonLink look="plain" download href={cvAddress(post)}>
            {t("post.sent_cv")}
          </ButtonLink>
          <span className="text-sm text-muted">
            {t(post.cv === "tailored" ? "post.sent_tailored" : "post.sent_original")}
          </span>
        </div>
      )}
    </Card>
  );
}

function DraftCard({ post, onDecision }: { post: Post; onDecision: () => void }) {
  const { t, date, fromCode } = useLanguage();
  const heading = useHeading(post);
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
      <Card {...heading}>
        <Result decision={decision} />
      </Card>
    );
  }
  const expires = post.expires_at && (
    <Badge look="warning" icon="clock">
      {t("post.expires", { date: date(post.expires_at) })}
    </Badge>
  );
  return (
    <Card {...heading} aside={expires}>
      <Facts>
        <Fact label="post.to" value={post.to} />
        {post.reason && <Fact label="post.reason" value={post.reason} />}
      </Facts>
      <PostText post={post} />
      <Field label={t("post.subject")} value={subject} onChange={(e) => setSubject(e.target.value)} disabled={busy} />
      <Field
        multiline
        label={t("post.body")}
        hint={t("post.signature")}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        disabled={busy}
      />
      {post.cv && post.cv !== "tailored" && <Notice>{t("post.no_tailored_cv")}</Notice>}
      {post.cv === "tailored" && (
        <Check label={t("post.original_cv")} checked={sendsOriginal} onChange={setSendsOriginal} />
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
      <div className="flex flex-wrap items-center gap-3 border-t border-line pt-5">
        <Button onClick={approve} disabled={busy}>
          {t(busy ? "action.working" : "action.approve")}
        </Button>
        <Button look="danger" onClick={reject} disabled={busy}>
          {t("action.reject")}
        </Button>
        <div className="flex flex-wrap gap-3 sm:ms-auto">
          {post.cv && (
            <ButtonLink look="plain" href={cvAddress(post)}>
              {t("post.view_cv")}
            </ButtonLink>
          )}
          <PostLink post={post} />
        </div>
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
