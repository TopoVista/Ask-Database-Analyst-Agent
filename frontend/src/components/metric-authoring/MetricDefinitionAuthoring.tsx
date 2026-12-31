"use client";
import React, {useRef, useState, useEffect, useId} from "react";
import {
  eligibleCaptures, eligibleTables, initialFields, numericTypes, textTypes, validateAuthoring, sameReview,
  type AuthorCommand, type AuthoringContext, type AuthoringFields, type Validation
} from "./metricAuthoringDraft";
import styles from "./MetricDefinitionAuthoring.module.css";

type Props = {
  context: AuthoringContext;
  question?: string;
  /** Deliberately injected by a test harness only. No production endpoint exists. */
  onSubmitDraft: (command: AuthorCommand) => Promise<void>;
  makeRequestId?: () => string;
};

export function MetricDefinitionAuthoring({context, question, onSubmitDraft, makeRequestId = () => crypto.randomUUID()}: Props) {
  const [fields, setFields] = useState(() => initialFields(context));
  const [review, setReview] = useState<Extract<Validation, {ok: true}> | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [status, setStatus] = useState<"idle" | "pending" | "error" | "submitted">("idle");
  const busy = useRef(false);
  const validationRef = useRef<HTMLDivElement>(null);
  const reviewRef = useRef<HTMLHeadingElement>(null);
  const ids = useId();
  const candidate = context.existing;
  const captures = eligibleCaptures(context);
  const capture = captures.find(c => c.id === fields.captureId);
  const tables = eligibleTables(capture);
  const table = tables.find(t => t.schema === fields.schema && t.table === fields.table);
  useEffect(() => { if (errors.length) validationRef.current?.focus(); }, [errors]);
  useEffect(() => { if (review) reviewRef.current?.focus(); }, [review]);
  function set<K extends keyof AuthoringFields>(key: K, value: AuthoringFields[K]) {
    setFields(old => ({...old, [key]: value}));
  }
  function prepare(event: React.FormEvent) {
    event.preventDefault();
    if (busy.current || review) return;
    const result = validateAuthoring(context, fields, makeRequestId());
    if (!result.ok) { setErrors(result.errors); return; }
    setErrors([]); setStatus("idle"); setReview(result);
  }
  async function submit() {
    if (!review || busy.current || status === "submitted") return;
    const current = validateAuthoring(context, fields, review.command.request_id);
    if (!sameReview(review, current)) {
      setStatus("idle"); setReview(null);
      setErrors(["The authorized evidence or metric version changed. Review the inputs again."]);
      return;
    }
    busy.current = true; setStatus("pending");
    try { await onSubmitDraft(review.command); setStatus("submitted"); }
    catch { setStatus("error"); }
    finally { busy.current = false; }
  }
  const locked = !!candidate;
  const disabled = status === "pending" || status === "submitted";
  const label = (key: string) => ids + "-" + key;
  return <section className={styles.root} aria-labelledby={label("title")}>
    <header className={styles.header}>
      <p className={styles.eyebrow}>MetricTrace / Proposed workflow</p>
      <h2 id={label("title")}>{candidate ? "Review a metric definition change" : "Record a metric definition"}</h2>
      <p>Prototype only. No live authoring endpoint or automatic execution is connected.</p>
      {context.role === "owner" && question && <div className={styles.question}><span>Investigation question</span><p>{question}</p></div>}
    </header>
    {context.role !== "owner" || captures.length === 0 ? <div className={styles.notice} role="status">
      {context.role !== "owner" ? "A verified owner workspace is required. No authoring controls are available." : "No compatible authorized ready capture is available. Capture evidence first."}
    </div> : review ? <div className={styles.review}>
      <h3 ref={reviewRef} tabIndex={-1}>Confirm the intended record</h3>
      <p>This records only a proposed definition in the test callback; it is not a verified calculation, publication or promotion.</p>
      <dl>
        <dt>Metric</dt><dd>{review.command.metric_name}</dd>
        <dt>Version</dt><dd>{candidate ? "Candidate " : "Attested baseline "}{review.command.expected_version + 1}</dd>
        <dt>Reference capture</dt><dd>{capture?.name ?? "Previously selected capture"} <code>{review.referenceHash.slice(0, 12)}…</code></dd>
        <dt>Captured table</dt><dd>{review.command.scope.schema}.{review.command.scope.table}</dd>
        <dt>Declared scope</dt><dd>{review.command.scope.grain} · {review.command.scope.report_start} to {review.command.scope.report_end}</dd>
        <dt>Rule</dt><dd>{review.command.template.aggregate === "count" ? "Count rows" : "Sum " + review.command.template.column}{review.command.template.filter_column ? " where " + review.command.template.filter_column + " equals " + review.command.template.filter_value : ""}</dd>
        <dt>Unit</dt><dd>{review.command.unit}{review.command.currency && review.command.currency !== review.command.unit ? " (" + review.command.currency + ")" : ""}</dd>
      </dl>
      <p className={styles.notice}>The reporting interval and grain are owner declarations. This draft does not verify capture rows or constrain them by date.</p>
      {status === "error" && <p role="alert" className={styles.error}>The draft callback failed. Retry the same reviewed request, or edit the inputs.</p>}
      {status === "submitted" && <p role="status">The test callback completed. No live calculation or publication is implied.</p>}
      {status === "pending" && <p role="status" aria-live="polite">Waiting for the draft callback…</p>}
      <div className={styles.actions}>
        <button type="button" className={styles.secondary} disabled={disabled} onClick={() => {setReview(null); setStatus("idle");}}>Edit inputs</button>
        <button type="button" className={styles.primary} disabled={disabled} onClick={submit}>
          {status === "error" ? "Retry same draft" : status === "pending" ? "Submitting draft…" : status === "submitted" ? "Draft callback completed" : "Confirm draft callback"}
        </button>
      </div>
    </div> : <form className={styles.form} onSubmit={prepare} noValidate>
      {errors.length > 0 && <div ref={validationRef} tabIndex={-1} role="alert" className={styles.error}><strong>Check these inputs</strong><ul>{errors.map(e => <li key={e}>{e}</li>)}</ul></div>}
      <fieldset>
        <legend>1 / Choose recorded evidence</legend>
        <label htmlFor={label("metric")}>Metric name</label>
        <input id={label("metric")} value={fields.metricName} onChange={e => set("metricName",e.target.value)} readOnly={locked}/>
        <label htmlFor={label("capture")}>Authorized ready capture</label>
        <select id={label("capture")} disabled={locked} value={fields.captureId} onChange={e => setFields(old => ({...old,captureId:e.target.value,schema:"",table:"",column:"",filterColumn:"",filterValue:""}))}>
          <option value="">Choose a capture</option>{captures.map(c => <option key={c.id} value={c.id}>{c.name} · {c.contentHash.slice(0,8)}</option>)}
        </select>
        <label htmlFor={label("table")}>Captured table</label>
        <select id={label("table")} disabled={locked || !capture} value={fields.schema && fields.table ? JSON.stringify([fields.schema, fields.table]) : ""} onChange={e => {const [schema,table] = JSON.parse(e.target.value || '["",""]');setFields(old => ({...old,schema,table,column:"",filterColumn:"",filterValue:""}));}}>
          <option value="">Choose a table</option>{tables.map(t => <option key={JSON.stringify([t.schema,t.table])} value={JSON.stringify([t.schema,t.table])}>{t.schema}.{t.table}</option>)}
        </select>
        <label htmlFor={label("grain")}>Declared row grain</label>
        <input id={label("grain")} value={fields.grain} onChange={e => set("grain", e.target.value)} readOnly={locked} placeholder="e.g. one row per order"/>
        <div className={styles.pair}>
          <div><label htmlFor={label("from")}>Report start</label><input id={label("from")} type="date" value={fields.reportStart} readOnly={locked} onChange={e=>set("reportStart",e.target.value)}/></div>
          <div><label htmlFor={label("to")}>Report end</label><input id={label("to")} type="date" value={fields.reportEnd} readOnly={locked} onChange={e=>set("reportEnd",e.target.value)}/></div>
        </div>
        <p className={styles.help}>Dates and grain describe what the owner intends to compare. They are not verified coverage.</p>
      </fieldset>
      <fieldset>
        <legend>2 / Define one metric rule</legend>
        <label htmlFor={label("aggregate")}>Calculation</label>
        <select id={label("aggregate")} value={fields.aggregate} disabled={locked} onChange={e => setFields(old=>({...old,aggregate:e.target.value as "count"|"sum",column:""}))}><option value="count">Count rows</option><option value="sum">Sum exact numeric column</option></select>
        {fields.aggregate === "sum" && <>
          <label htmlFor={label("column")}>Numeric column</label><select id={label("column")} value={fields.column} onChange={e=>set("column",e.target.value)}><option value="">Choose a column</option>{table?.columns.filter(c=>numericTypes.has(c.type)).map(c=><option key={c.name} value={c.name}>{c.name}</option>)}</select>
          <div className={styles.pair}><div><label htmlFor={label("unit")}>Unit</label><input id={label("unit")} value={fields.unit} readOnly={locked} onChange={e=>set("unit",e.target.value)} placeholder="INR"/></div><div><label htmlFor={label("currency")}>Currency (optional)</label><input id={label("currency")} value={fields.currency} readOnly={locked} onChange={e=>set("currency",e.target.value)} placeholder="INR"/></div></div>
        </>}
        <label htmlFor={label("filter")}>Optional text equality filter</label>
        <select id={label("filter")} value={fields.filterColumn} onChange={e=>setFields(old=>({...old,filterColumn:e.target.value,filterValue:""}))}><option value="">No filter</option>{table?.columns.filter(c=>textTypes.has(c.type)).map(c=><option key={c.name} value={c.name}>{c.name}</option>)}</select>
        {fields.filterColumn && <><label htmlFor={label("filter-value")}>Equals value</label><input id={label("filter-value")} value={fields.filterValue} onChange={e=>set("filterValue",e.target.value)} maxLength={120}/></>}
      </fieldset>
      <fieldset>
        <legend>3 / Record without publishing</legend>
        <p className={styles.version}>{candidate ? "Expected latest version: " + candidate.expectedVersion + " · append candidate " + (candidate.expectedVersion+1) : "Expected version: 0 · first baseline"}</p>
        {!candidate && <label className={styles.check}><input type="checkbox" checked={fields.attested} onChange={e=>set("attested",e.target.checked)}/><span>I confirm this records the previously reported rule, not a verified result.</span></label>}
        <p className={styles.help}>No queries, data writes, monitoring, or promotion occur in this prototype.</p>
      </fieldset>
      <div className={styles.actions}><button type="submit" className={styles.primary}>Review definition</button></div>
    </form>}
  </section>;
}
