"use client";

import { HStack } from "@astryxdesign/core/HStack";
import "@astryxdesign/core/astryx.css";
import {
  Backpack, Check, CircleHelp, Compass, CupSoda, Headphones, Inbox, Lamp,
  Layers, Minus, Mountain, Package, Plus, ReceiptText, RotateCcw, Send, ShoppingBag,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { BrandMark } from "@/components/brand/BrandMark";
import {
  DemoRequestError, EMPTY_SESSION, getSessionToken, loadStore, sendTurn,
  type Action, type DemoMessage, type DemoStore, type Product,
} from "./demo-api";
import styles from "./demo.module.css";

const prompts = [
  { icon: Layers, label: "Compare the daypack and flask", text: "Compare the Ridge Daypack and the Summit Flask." },
  { icon: Package, label: "Check lantern stock", text: "Is the Camp Lantern in stock?" },
  { icon: Compass, label: "Find gear under $40", text: "What gear do you have under $40?" },
];

const panels = [
  { name: "Catalog", icon: Package },
  { name: "Basket", icon: ShoppingBag },
  { name: "Inbox", icon: Inbox },
] as const;

const productIcons = { PACK: Backpack, FLASK: CupSoda, LANTERN: Lamp };
const byRole = { customer: "You", assistant: "Trail Supply assistant", staff: "Staff", system: "Store update" };

function money(amount: string | number, currency: string) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency }).format(Number(amount));
}

function Message({ message }: { message: DemoMessage }) {
  return (
    <li className={styles.message} data-role={message.role}>
      <strong>{byRole[message.role]}</strong>
      <p>{message.text}</p>
      {message.receipt && (
        <section className={styles.receipt} aria-label="Sample receipt">
          <h3><ReceiptText size={16} /> Sample receipt</h3>
          <ul>
            {message.receipt.items.map((item) => (
              <li key={item.title}>
                <span>{item.quantity} × {item.title}</span>
                <b>{money(item.total, message.receipt!.currency)}</b>
              </li>
            ))}
          </ul>
          <footer><span>Total</span><b>{money(message.receipt.total, message.receipt.currency)}</b></footer>
        </section>
      )}
    </li>
  );
}

type PendingTurn = { id: string; action: Action };

export function DemoChat() {
  const [store, setStore] = useState<DemoStore | null>(null);
  const [session, setSession] = useState(EMPTY_SESSION);
  const [panel, setPanel] = useState<(typeof panels)[number]["name"]>("Catalog");
  const [basket, setBasket] = useState<Record<string, number>>({});
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState<PendingTurn | null>(null);
  const log = useRef<HTMLOListElement>(null);
  const requestActive = useRef(false);

  const refresh = useCallback(async () => {
    if (requestActive.current) return;
    requestActive.current = true;
    setLoading(true);
    setError(null);
    try {
      const next = await loadStore(getSessionToken());
      setStore(next);
      setSession(next.session);
    } catch (cause) {
      setError(cause instanceof DemoRequestError ? cause.message : "This browser couldn’t start a demo session.");
    } finally {
      requestActive.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [session.messages.length, busy]);

  const products = store?.products ?? [];
  const basketLines = products.filter((product) => (basket[product.id] ?? 0) > 0);
  const itemCount = basketLines.reduce((count, product) => count + basket[product.id], 0);
  const ready = !!store && !busy && !loading && !retry;

  async function submit(action: Action, previousId?: string) {
    if (!store || requestActive.current) return;
    requestActive.current = true;
    setBusy(true);
    setError(null);
    setRetry(null);
    let id = previousId;
    try {
      id ??= crypto.randomUUID();
      const next = await sendTurn(getSessionToken(), id, action);
      setSession(next);
      if (action.kind === "chat") setText((draft) => draft.trim() === action.text ? "" : draft);
      if (action.kind === "checkout") setBasket({});
      if (action.kind === "handoff") setPanel("Inbox");
    } catch (cause) {
      setError(cause instanceof DemoRequestError ? cause.message : "The turn couldn’t be completed.");
      if (id && cause instanceof DemoRequestError && cause.retryable) setRetry({ id, action });
    } finally {
      requestActive.current = false;
      setBusy(false);
    }
  }

  function reset() {
    if (requestActive.current) return;
    getSessionToken(true);
    setSession(EMPTY_SESSION);
    setBasket({});
    setText("");
    setPanel("Catalog");
    setRetry(null);
    setError(null);
  }

  function changeQuantity(product: Product, amount: number) {
    setBasket((items) => ({
      ...items,
      [product.id]: Math.max(0, Math.min(12, product.stock_quantity, (items[product.id] ?? 0) + amount)),
    }));
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (ready && text.trim()) void submit({ kind: "chat", text: text.trim() });
  }

  return (
    <main className={styles.page}>
      <header className={styles.topbar}>
        <HStack gap={1.5} vAlign="center"><BrandMark size="small" /><b>Chatrio</b></HStack>
        <Link href="/login">Merchant sign in</Link>
      </header>

      <section className={styles.frame} aria-labelledby="demo-heading">
        <header className={styles.hero}>
          <section>
            <h1 id="demo-heading">A shop you can talk to.</h1>
            <p>Find trail gear, check stock, and try a checkout at Trail Supply.</p>
          </section>
          <p className={styles.demoLabel}><Compass size={16} /> Interactive demo</p>
        </header>

        <section className={styles.workspace} aria-label="Trail Supply demo workspace">
          <section className={styles.chat} aria-labelledby="chat-heading">
            <header className={styles.chatHeader}>
              <HStack gap={1.5} vAlign="center">
                <i className={styles.shopIcon}><Mountain size={22} aria-hidden="true" /></i>
                <section>
                  <h2 id="chat-heading">Trail Supply</h2>
                  <p>{session.handed_off ? "Staff handoff requested" : store?.mode === "live" ? "Live AI assistant" : "Guided assistant"}</p>
                </section>
              </HStack>
              <button type="button" className={styles.quiet} onClick={reset} disabled={busy || loading || !store}>
                <RotateCcw size={15} /> New chat
              </button>
            </header>

            <ol className={styles.log} ref={log} role="log" aria-label="Conversation" aria-live="polite" tabIndex={0}>
              <li className={styles.message} data-role="assistant">
                <strong>Trail Supply assistant</strong>
                <p>Welcome to Trail Supply. What gear can I help you find?</p>
              </li>
              {session.messages.map((message) => <Message key={message.id} message={message} />)}
              {busy && <li className={styles.pending}>Working on your request…</li>}
            </ol>

            <section className={styles.composer}>
              {!session.messages.length && (
                <ul className={styles.prompts} aria-label="Suggested questions">
                  {prompts.map(({ icon: Icon, label, text: prompt }) => (
                    <li key={label}>
                      <button className={styles.quiet} disabled={!ready} onClick={() => void submit({ kind: "chat", text: prompt })}>
                        <Icon size={15} />{label}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {error && (
                <section className={styles.problem} role="alert">
                  <p>{error}</p>
                  {retry && <button className={styles.quiet} onClick={() => void submit(retry.action, retry.id)}>Retry turn</button>}
                  {!store && <button className={styles.quiet} disabled={loading} onClick={() => void refresh()}>Reload store</button>}
                </section>
              )}
              <form className={styles.form} onSubmit={send}>
                <input aria-label="Your message" placeholder="Ask about gear, prices, or stock…" value={text}
                  onChange={(event) => setText(event.target.value)} maxLength={600} disabled={!store} />
                <button className={styles.primary} type="submit" disabled={!ready || !text.trim()}>
                  <Send size={16} aria-hidden="true" /> Send
                </button>
              </form>
              <p className={styles.help}>Use sample details only. The demo takes no payments.</p>
            </section>
          </section>

          <aside className={styles.side} aria-label="Store tools">
            <nav className={styles.tabs} aria-label="Store views">
              {panels.map(({ name, icon: Icon }) => (
                <button type="button" key={name} onClick={() => setPanel(name)} aria-pressed={panel === name}>
                  <Icon size={16} aria-hidden="true" /> {name}{name === "Basket" && itemCount > 0 && ` (${itemCount})`}
                </button>
              ))}
            </nav>

            {panel === "Catalog" && (
              <section className={styles.sideBody} aria-label="Trail gear">
                <h2>Trail gear</h2>
                {loading && !store && <p role="status">Loading the sample catalog…</p>}
                {!loading && !products.length && <p>{store ? "The sample catalog is empty." : "The catalog is unavailable."}</p>}
                <ul className={styles.productList}>
                  {products.map((product) => {
                    const Icon = productIcons[product.sku as keyof typeof productIcons] ?? Package;
                    return (
                      <li key={product.id} className={styles.product}>
                        <i className={styles.productIcon} data-sku={product.sku}><Icon size={23} aria-hidden="true" /></i>
                        <section>
                          <h3>{product.title}</h3>
                          <p>{product.description}</p>
                          <strong>{money(product.price, product.currency)}</strong>
                          <small>{product.stock_quantity ? `${product.stock_quantity} in stock` : "Sold out"}</small>
                        </section>
                        <button type="button" className={styles.iconButton} aria-label={`Add ${product.title} to basket`}
                          disabled={!ready || session.handed_off || (basket[product.id] ?? 0) >= Math.min(12, product.stock_quantity)}
                          onClick={() => changeQuantity(product, 1)}><Plus size={18} aria-hidden="true" /></button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}

            {panel === "Basket" && (
              <section className={styles.sideBody} aria-label="Your basket">
                <h2>Your basket</h2>
                {!basketLines.length && <p>Add in-stock gear from the catalog to preview an order.</p>}
                <ul className={styles.basketList}>
                  {basketLines.map((product) => (
                    <li key={product.id}>
                      <section><h3>{product.title}</h3><p>{money(product.price, product.currency)} each</p></section>
                      <HStack gap={1} vAlign="center">
                        <button className={styles.iconButton} aria-label={`Remove one ${product.title}`} disabled={!ready}
                          onClick={() => changeQuantity(product, -1)}><Minus size={16} /></button>
                        <strong aria-label={`Quantity ${basket[product.id]}`}>{basket[product.id]}</strong>
                        <button className={styles.iconButton} aria-label={`Add one ${product.title}`}
                          disabled={!ready || basket[product.id] >= Math.min(12, product.stock_quantity)}
                          onClick={() => changeQuantity(product, 1)}><Plus size={16} /></button>
                      </HStack>
                    </li>
                  ))}
                </ul>
                {!!basketLines.length && (
                  <button className={styles.primary} disabled={!ready || session.handed_off}
                    onClick={() => void submit({ kind: "checkout", items: basketLines.map((product) => ({ product_id: product.id, quantity: basket[product.id] })) })}>
                    <ReceiptText size={17} /> Preview checkout
                  </button>
                )}
              </section>
            )}

            {panel === "Inbox" && (
              <section className={styles.sideBody} aria-label="Merchant inbox view">
                <h2>Merchant inbox</h2>
                <p>See how this conversation appears to the store.</p>
                <p className={styles.inboxStatus}><Check size={16} /> {session.handed_off ? "Waiting for staff" : "Assistant handling chat"}</p>
                {session.messages.length > 0 ? (
                  <ol className={styles.inboxLog} tabIndex={0} aria-label="Recorded conversation activity">
                    {session.messages.map((message) => (
                      <li key={message.id}>
                        <strong>{message.role === "customer" ? "Web visitor" : byRole[message.role]}</strong>
                        <p>{message.text}</p>
                        {message.activity.length > 0 && <small>{message.activity.join(", ")}</small>}
                      </li>
                    ))}
                  </ol>
                ) : <p className={styles.emptyInbox}><CircleHelp size={16} /> Send a message to see its activity here.</p>}
                <HStack gap={1} wrap="wrap">
                  <button className={styles.quiet} disabled={!ready || session.handed_off}
                    onClick={() => void submit({ kind: "handoff" })}><Headphones size={16} /> Request staff</button>
                  <button className={styles.quiet} disabled={!ready || !session.conversation_id}
                    onClick={() => void refresh()}><RotateCcw size={15} /> Refresh</button>
                </HStack>
              </section>
            )}
          </aside>
        </section>
      </section>
    </main>
  );
}
