"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api, getToken, money, type Account, type Cart, type Dish, type GenieReply, type Order, type Preview, type Restaurant } from "./lib/api";

type View = "chat" | "profile" | "orders" | "tracking";
type ChatMessage = { role: "user" | "assistant"; content: string; time: string; trace?: GenieReply["trace"]; preview?: Preview | null; orderId?: string | null };
type Conversation = { id: string; title: string; updated: string };

const dishPhotos = [
  "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=900&q=85",
  "https://images.unsplash.com/photo-1547592180-85f173990554?auto=format&fit=crop&w=900&q=85",
  "https://images.unsplash.com/photo-1540189549336-e6e99c3679fe?auto=format&fit=crop&w=900&q=85",
];

function Icon({ name, size = 20 }: { name: string; size?: number }) {
  const common = { width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  const paths: Record<string, React.ReactNode> = {
    chat: <><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-6.5A7.5 7.5 0 1 1 20 11.5Z"/><path d="M8 11h8M8 14h5"/></>,
    bag: <><path d="M5 8h14l1 13H4L5 8Z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/></>,
    user: <><circle cx="12" cy="8" r="3.3"/><path d="M5 20a7 7 0 0 1 14 0"/></>,
    clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    plus: <><path d="M12 5v14M5 12h14"/></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6"/></>,
    pin: <><path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.4"/></>,
    spark: <><path d="m12 3 1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z"/><path d="m19 15 .7 2.3L22 18l-2.3.7L19 21l-.7-2.3L16 18l2.3-.7L19 15Z"/></>,
    leaf: <><path d="M20 4C10 4 5 8 5 14a5 5 0 0 0 5 5c6 0 10-5 10-15Z"/><path d="M4 21c2-5 5-8 11-11"/></>,
    send: <><path d="m21 3-7.2 18-3.4-7.4L3 10.2 21 3Z"/><path d="M10.4 13.6 15 9"/></>,
    close: <><path d="m6 6 12 12M18 6 6 18"/></>,
  };
  return <svg {...common} aria-hidden="true">{paths[name] ?? paths.spark}</svg>;
}

function Logo() {
  return <Link className="brand" href="/"><span className="brand-mark">t</span><span>Twiggy<span className="brand-light">Genie</span></span></Link>;
}

export function AppShell({ view, orderId }: { view: View; orderId?: string }) {
  const pathname = usePathname();
  const router = useRouter();
  const [token, setToken] = useState<string | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [trackedOrder, setTrackedOrder] = useState<Order | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewAddress, setPreviewAddress] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [budgetApproved, setBudgetApproved] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState("");
  const [draft, setDraft] = useState("");
  const [revealing, setRevealing] = useState<{ time: string; content: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [mobileCart, setMobileCart] = useState(false);
  const [selectedRestaurant, setSelectedRestaurant] = useState("");
  const [allergensText, setAllergensText] = useState("");
  const [diet, setDiet] = useState<Account["profile"]["diet"]>("veg");
  const [budget, setBudget] = useState("500");

  const loadCart = useCallback(async (auth: string) => {
    const next = await api<Cart>("/api/cart", auth);
    setCart(next);
    return next;
  }, []);

  const loadCatalog = useCallback(async (auth: string, city: string | null, currentDiet: string) => {
    if (!city) return;
    const dietary = currentDiet === "veg" || currentDiet === "jain" ? "vegetarian" : currentDiet === "eggetarian" ? "eggetarian" : undefined;
    const params = new URLSearchParams({ city, is_open: "true", limit: "8" });
    if (dietary) params.set("dietary_classification", dietary);
    try {
      const found = await api<Restaurant[]>(`/api/restaurants?${params.toString()}`, auth);
      setRestaurants(found);
      if (found.length) {
        const restaurant = found[0];
        setSelectedRestaurant(restaurant.id);
        const menu = await api<{ dishes: Dish[] }>(`/api/restaurants/${restaurant.id}/menu`, auth);
        setDishes(menu.dishes.filter((dish) => dish.is_available && dish.orderable).slice(0, 3));
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Restaurant discovery failed.");
    }
  }, []);

  useEffect(() => {
    const auth = getToken();
    if (!auth) {
      setLoading(false);
      return;
    }
    setToken(auth);
    const activeId = window.localStorage.getItem("twiggy_conversation_id") || crypto.randomUUID();
    const storedConversations = JSON.parse(window.localStorage.getItem("twiggy_conversations") || "[]") as Conversation[];
    const storedMessages = JSON.parse(window.localStorage.getItem(`twiggy_messages_${activeId}`) || "[]") as ChatMessage[];
    setConversationId(activeId);
    setConversations(storedConversations);
    setMessages(storedMessages);
    window.localStorage.setItem("twiggy_conversation_id", activeId);
    Promise.all([
      api<Account>("/api/users/me", auth),
      loadCart(auth),
      api<Order[]>("/api/orders?limit=30", auth),
    ]).then(async ([me, , userOrders]) => {
      setAccount(me);
      if (me.profile.addresses.length) setPreviewAddress(me.profile.addresses[0].id);
      setDiet(me.profile.diet);
      setBudget(String(me.profile.default_food_budget));
      setAllergensText(me.profile.allergens.join(", "));
      setOrders(userOrders);
      await loadCatalog(auth, me.profile.city, me.profile.diet);
      if (view === "tracking" && orderId) {
        const details = await api<Order>(`/api/orders/${orderId}`, auth);
        setTrackedOrder(details);
      }
    }).catch((caught) => {
      setError(caught instanceof Error ? caught.message : "Couldn't load your account.");
      if (caught instanceof Error && caught.message.toLowerCase().includes("credential")) {
        window.localStorage.removeItem("twiggy_token");
        router.replace("/login");
      }
    }).finally(() => setLoading(false));
  }, [loadCart, loadCatalog, orderId, router, view]);

  const navItems = [
    { href: "/", label: "Genie chat", icon: "chat" },
    { href: "/orders", label: "Your orders", icon: "bag" },
    { href: "/profile", label: "Preferences", icon: "user" },
  ];
  const currentTitle = view === "chat" ? "Your food, figured out." : view === "profile" ? "Your preferences" : view === "orders" ? "Your orders" : "Order tracking";
  const cartCount = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;

  function beginConversation() {
    const id = crypto.randomUUID();
    setConversationId(id);
    setMessages([]);
    setPreview(null);
    setError("");
    window.localStorage.setItem("twiggy_conversation_id", id);
  }

  function persistMessages(next: ChatMessage[], id = conversationId) {
    setMessages(next);
    window.localStorage.setItem(`twiggy_messages_${id}`, JSON.stringify(next));
    const conversationsNext = [{ id, title: next.find((item) => item.role === "user")?.content.slice(0, 36) || "A fresh start", updated: new Date().toISOString() }, ...conversations.filter((item) => item.id !== id)].slice(0, 12);
    setConversations(conversationsNext);
    window.localStorage.setItem("twiggy_conversations", JSON.stringify(conversationsNext));
  }

  async function sendChat(event?: FormEvent, forcedMessage?: string) {
    event?.preventDefault();
    const text = forcedMessage ?? draft.trim();
    if (!text || !token || busy) return;
    setError("");
    setBusy(true);
    setDraft("");
    const userMessage: ChatMessage = { role: "user", content: text, time: new Date().toISOString() };
    const withUser = [...messages, userMessage];
    persistMessages(withUser);
    try {
      const reply = await api<GenieReply>("/api/genie/chat", token, { method: "POST", body: JSON.stringify({ conversation_id: conversationId, message: text }) });
      const assistantMessage: ChatMessage = { role: "assistant", content: reply.message, time: new Date().toISOString(), trace: reply.trace, preview: reply.preview, orderId: reply.order_id };
      persistMessages([...withUser, assistantMessage]);
      setRevealing({ time: assistantMessage.time, content: "" });
      for (let index = 0; index < reply.message.length; index += 14) {
        setRevealing({ time: assistantMessage.time, content: reply.message.slice(0, index + 14) });
        await new Promise((resolve) => window.setTimeout(resolve, 8));
      }
      setRevealing(null);
      if (reply.preview) {
        setPreview(reply.preview);
        setPreviewAddress(reply.preview.delivery_address.id);
        setBudgetApproved(false);
      }
      if (reply.order_id) {
        const order = await api<Order>(`/api/orders/${reply.order_id}`, token);
        setTrackedOrder(order);
        setOrders((current) => [order, ...current.filter((item) => item.id !== order.id)]);
      }
      await loadCart(token);
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "Genie couldn't reply right now.";
      setError(message);
      const failed: ChatMessage = { role: "assistant", content: `I couldn't complete that request. ${message}`, time: new Date().toISOString() };
      persistMessages([...withUser, failed]);
    } finally {
      setBusy(false);
    }
  }

  async function addDish(dish: Dish) {
    if (!token) return;
    setError("");
    try {
      const item = await api<{ id: string }>("/api/cart/items", token, { method: "POST", body: JSON.stringify({ dish_id: dish.id, quantity: 1 }) });
      const updated = await loadCart(token);
      setPreview(null);
      setNotice(`${dish.name} added to your cart.`);
      window.setTimeout(() => setNotice(""), 3000);
      if (view === "chat") {
        const card = document.getElementById(`dish-${dish.id}`);
        card?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
      void item;
      void updated;
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't add that dish.");
    }
  }

  async function selectRestaurant(restaurant: Restaurant) {
    if (!token) return;
    setSelectedRestaurant(restaurant.id);
    try {
      const menu = await api<{ dishes: Dish[] }>(`/api/restaurants/${restaurant.id}/menu`, token);
      setDishes(menu.dishes.filter((dish) => dish.is_available && dish.orderable).slice(0, 3));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't load this menu.");
    }
  }

  async function changeQuantity(itemId: string, quantity: number) {
    if (!token) return;
    try {
      if (quantity <= 0) await api<void>(`/api/cart/items/${itemId}`, token, { method: "DELETE" });
      else await api(`/api/cart/items/${itemId}`, token, { method: "PUT", body: JSON.stringify({ quantity }) });
      await loadCart(token);
      setPreview(null);
      setNotice("Cart updated. Please create a fresh order preview.");
      window.setTimeout(() => setNotice(""), 3500);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't update the cart.");
    }
  }

  async function createPreview() {
    if (!token || !cart?.items.length) return;
    if (!previewAddress) {
      setError("Add or choose a saved delivery address in Preferences before previewing your order.");
      return;
    }
    if (!latitude.trim() || !longitude.trim() || !Number.isFinite(Number(latitude)) || !Number.isFinite(Number(longitude))) {
      setError("Enter delivery latitude and longitude so Twiggy Genie can estimate the route.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const next = await api<Preview>("/api/orders/preview", token, { method: "POST", body: JSON.stringify({ delivery_address_id: previewAddress, destination_latitude: Number(latitude), destination_longitude: Number(longitude) }) });
      setPreview(next);
      setBudgetApproved(false);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't prepare an order preview.");
    } finally {
      setBusy(false);
    }
  }

  async function approvePreview() {
    if (!token || !preview) return;
    setBusy(true);
    setError("");
    try {
      const placed = await api<Order>("/api/orders", token, { method: "POST", body: JSON.stringify({ confirmation_id: preview.confirmation_id, budget_approved: budgetApproved }) });
      setOrders((current) => [placed, ...current.filter((item) => item.id !== placed.id)]);
      setTrackedOrder(placed);
      setPreview(null);
      await loadCart(token);
      setNotice("Your order is confirmed.");
      router.push(`/tracking/${placed.id}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't place the order.");
      setPreview(null);
    } finally {
      setBusy(false);
    }
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setBusy(true);
    setError("");
    try {
      const updated = await api<Account>("/api/users/me", token, { method: "PATCH", body: JSON.stringify({ diet, allergens: allergensText.split(",").map((item) => item.trim()).filter(Boolean), default_food_budget: Number(budget), city: account?.profile.city }) });
      setAccount(updated);
      setNotice("Preferences saved.");
      window.setTimeout(() => setNotice(""), 2800);
      await loadCatalog(token, updated.profile.city, updated.profile.diet);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't save your preferences.");
    } finally {
      setBusy(false);
    }
  }

  async function addAddress(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    try {
      const address = await api<Account["profile"]["addresses"][number]>("/api/users/me/addresses", token, { method: "POST", body: JSON.stringify({ label: form.get("label"), recipient_name: form.get("recipient_name"), line1: form.get("line1"), city: form.get("address_city"), state: form.get("state"), postal_code: form.get("postal_code") }) });
      setAccount((current) => current ? { ...current, profile: { ...current.profile, addresses: [...current.profile.addresses, address] } } : current);
      setPreviewAddress(address.id);
      setNotice("Delivery address saved.");
      event.currentTarget.reset();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't save the address.");
    } finally {
      setBusy(false);
    }
  }

  async function loadTracking(id: string) {
    if (!token) return;
    try {
      const order = await api<Order>(`/api/orders/${id}`, token);
      setTrackedOrder(order);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't load tracking.");
    }
  }

  const orderForTrack = useMemo(() => trackedOrder || orders.find((item) => item.id === orderId) || null, [trackedOrder, orders, orderId]);

  if (loading) return <div className="app-loading"><span className="spinner" /> Preparing your table…</div>;
  if (!token || !account) return <main className="welcome-screen"><Logo /><div className="welcome-card"><div className="welcome-illustration">🍜</div><span className="eyebrow">MEET YOUR FOOD COMPANION</span><h1>Good food finds<br />its way to you.</h1><p>Chat naturally, explore real menus, and stay in control at checkout.</p><div className="welcome-actions"><Link className="button button-primary" href="/signup">Create account <Icon name="arrow" size={18} /></Link><Link className="button button-quiet" href="/login">Sign in</Link></div><small>Menus and prices come from your connected Twiggy Genie backend.</small></div></main>;

  return (
    <div className="app-frame">
      <aside className="sidebar">
        <Logo />
        <button className="new-chat" onClick={beginConversation}><Icon name="plus" size={17} /> New conversation</button>
        <p className="side-label">WORKSPACE</p>
        <nav className="side-nav">{navItems.map((item) => <Link key={item.href} href={item.href} className={pathname === item.href ? "active" : ""}><Icon name={item.icon} size={18} />{item.label}</Link>)}</nav>
        <div className="conversation-list"><p className="side-label">RECENT CHATS</p>{conversations.length ? conversations.slice(0, 5).map((item) => <button key={item.id} className={conversationId === item.id ? "conversation active" : "conversation"} onClick={() => { setConversationId(item.id); setMessages(JSON.parse(window.localStorage.getItem(`twiggy_messages_${item.id}`) || "[]") as ChatMessage[]); window.localStorage.setItem("twiggy_conversation_id", item.id); setPreview(null); }}>{item.title}</button>) : <p className="side-empty">Your conversations will show up here.</p>}</div>
        <div className="sidebar-bottom"><div className="side-help"><span className="help-icon"><Icon name="leaf" size={18} /></span><div><strong>Thoughtful by design</strong><small>Your food preferences guide every suggestion.</small></div></div><Link href="/profile" className="side-profile"><span className="avatar">{(account.profile.full_name || account.email).slice(0, 1).toUpperCase()}</span><span className="side-profile-copy"><strong>{account.profile.full_name || account.email.split("@")[0]}</strong><small>{account.profile.city || "Your account"}</small></span><span className="more-dots">···</span></Link></div>
      </aside>

      <main className="main-area">
        <header className="topbar"><div className="mobile-logo"><Logo /></div><div><p className="top-kicker">{view === "chat" ? "YOUR PERSONAL FOOD ASSISTANT" : "YOUR TWIGGY GENIE ACCOUNT"}</p><h1>{currentTitle}</h1></div><div className="top-actions"><span className="city-chip"><Icon name="pin" size={15} />{account.profile.city || "Choose your city"}</span><Link className="icon-button" href="/orders" aria-label="Order history"><Icon name="clock" /></Link><button className="mobile-cart-button" onClick={() => setMobileCart((value) => !value)}><Icon name="bag" size={18} /><span>{cartCount}</span></button></div></header>
        {(error || notice) && <div className={error ? "notice-bar error" : "notice-bar success"} role={error ? "alert" : "status"}>{error || notice}<button aria-label="Dismiss" onClick={() => { setError(""); setNotice(""); }}><Icon name="close" size={15} /></button></div>}

        {view === "chat" && <div className="chat-layout">
          <section className="chat-column">
            {messages.length === 0 ? <div className="chat-empty">
              <div className="genie-orb"><span>✳</span><i>✦</i></div>
              <span className="eyebrow">YOUR NEXT MEAL STARTS HERE</span>
              <h2>Tell me what sounds<br />good today.</h2>
              <p>Share a craving, your budget, or ingredients to avoid. I’ll look at real menus around {account.profile.city || "you"}.</p>
              <div className="prompt-grid">{["Something spicy under ₹300", "Comfort food, vegetarian", "A quick lunch with no peanuts"].map((prompt) => <button key={prompt} className="prompt-card" onClick={() => setDraft(prompt)}><span>✧</span>{prompt}<Icon name="arrow" size={16} /></button>)}</div>
            </div> : <div className="message-feed">{messages.map((message, index) => { const content = revealing?.time === message.time ? revealing.content : message.content; return <article key={`${message.time}-${index}`} className={`message-row ${message.role}`}><div className="message-avatar">{message.role === "assistant" ? <span className="mini-genie">✳</span> : (account.profile.full_name || account.email).slice(0, 1).toUpperCase()}</div><div className="message-body"><div className="message-meta"><strong>{message.role === "assistant" ? "Genie" : "You"}</strong><span>{new Date(message.time).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</span></div><div className="message-text">{content.split("\n").map((line, lineIndex) => <p key={lineIndex}>{line}</p>)}{revealing?.time === message.time && <span className="stream-caret" aria-label="Genie is responding" />}</div>{message.trace && message.trace.length > 0 && <details className="trace-panel"><summary><span className="trace-pulse" /> {message.trace.length} backend tool calls <span>View trace</span></summary><div className="trace-list">{message.trace.map((trace, traceIndex) => <div key={`${trace.tool}-${traceIndex}`}><span className="trace-index">0{traceIndex + 1}</span><div><strong>{trace.tool}</strong><small>{trace.result}</small></div><span className="trace-done">✓</span></div>)}</div></details>}{message.orderId && <Link className="inline-order-link" href={`/tracking/${message.orderId}`}>Track order <Icon name="arrow" size={15} /></Link>}</div></article>; })}{busy && !revealing && <div className="thinking-row"><span className="mini-genie">✳</span><div><strong>Genie is thinking</strong><span className="thinking-dots"><i /><i /><i /></span></div></div>}<div className="recommendations-heading"><div><span className="eyebrow">FROM THE MENU</span><h3>Real dishes around you</h3></div><span className="live-tag"><i /> LIVE MENU</span></div><RestaurantCards restaurants={restaurants.slice(0, 3)} dishes={dishes} onAdd={addDish} onSelect={(restaurant) => void selectRestaurant(restaurant)} selectedRestaurant={selectedRestaurant} /></div>}
            {messages.length > 0 && <div className="chat-catalog"><div className="recommendations-heading"><div><span className="eyebrow">FROM THE MENU</span><h3>Real dishes around you</h3></div><span className="live-tag"><i /> LIVE MENU</span></div><RestaurantCards restaurants={restaurants.slice(0, 3)} dishes={dishes} onAdd={addDish} onSelect={(restaurant) => void selectRestaurant(restaurant)} selectedRestaurant={selectedRestaurant} /></div>}
            <form className="composer" onSubmit={(event) => void sendChat(event)}><div className="composer-top"><span><Icon name="spark" size={15} /> Genie can help with cravings, changes, and tracking</span><span>↵ Send</span></div><textarea value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Tell Genie what you’re in the mood for…" rows={2} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void sendChat(); } }} /><div className="composer-bottom"><span>Diet-aware · Real menu prices · Approval required</span><button className="send-button" type="submit" disabled={busy || !draft.trim()} aria-label="Send message"><Icon name="send" size={18} /></button></div></form>
          </section>
          <aside className={mobileCart ? "cart-column show-mobile" : "cart-column"}><DestinationFields latitude={latitude} longitude={longitude} setLatitude={setLatitude} setLongitude={setLongitude} /><CartPanel cart={cart} addresses={account.profile.addresses} preview={preview} previewAddress={previewAddress} setPreviewAddress={setPreviewAddress} busy={busy} budgetApproved={budgetApproved} setBudgetApproved={setBudgetApproved} onQuantity={changeQuantity} onPreview={createPreview} onApprove={approvePreview} onDismissPreview={() => setPreview(null)} onClose={() => setMobileCart(false)} /></aside>
        </div>}

        {view === "profile" && <div className="content-page"><section className="page-intro"><span className="eyebrow">MAKE IT PERSONAL</span><h2>Your preferences,<br />your kind of good.</h2><p>Genie uses these settings to narrow real menus and keep suggestions aligned with what matters to you.</p></section><div className="settings-grid"><form className="settings-card" onSubmit={(event) => void saveProfile(event)}><div className="settings-card-heading"><span className="settings-icon mint"><Icon name="leaf" /></span><div><h3>Food preferences</h3><p>Used for restaurant search and safety checks.</p></div></div><label>Dietary preference<select value={diet} onChange={(event) => setDiet(event.target.value as Account["profile"]["diet"])}><option value="veg">Vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option><option value="nonveg">Non vegetarian</option></select></label><label>Allergens and ingredients to avoid<input value={allergensText} onChange={(event) => setAllergensText(event.target.value)} placeholder="Peanuts, shellfish…" /><small>Separate entries with commas. Unknown dish allergen data is treated carefully.</small></label><label>Usual food budget<div className="input-with-prefix"><span>₹</span><input type="number" min="0" value={budget} onChange={(event) => setBudget(event.target.value)} /></div></label><button className="button button-primary" disabled={busy}>Save preferences <Icon name="arrow" size={17} /></button></form><div className="settings-card address-card"><div className="settings-card-heading"><span className="settings-icon peach"><Icon name="pin" /></span><div><h3>Delivery addresses</h3><p>Saved addresses available to Genie.</p></div></div>{account.profile.addresses.length ? account.profile.addresses.map((address) => <div className="address-line" key={address.id}><span className="address-pin">⌂</span><div><strong>{address.label}</strong><small>{address.line1}{address.line2 ? `, ${address.line2}` : ""}, {address.city}</small></div><span className="address-check">✓</span></div>) : <div className="empty-note">No addresses saved yet. Add one so Genie can prepare a checkout preview.</div>}<form className="address-form" onSubmit={(event) => void addAddress(event)}><strong>Add an address</strong><div className="address-form-grid"><label>Label<input name="label" required placeholder="Home" /></label><label>Recipient<input name="recipient_name" required placeholder="Your name" /></label><label className="wide">Street address<input name="line1" required placeholder="Apartment and street" /></label><label>City<input name="address_city" required defaultValue={account.profile.city || ""} /></label><label>State<input name="state" required placeholder="Karnataka" /></label><label>Postal code<input name="postal_code" required placeholder="560001" /></label></div><button className="button button-outline" disabled={busy}>Save address</button></form></div></div></div>}

        {view === "orders" && <div className="content-page"><section className="page-intro order-intro"><span className="eyebrow">YOUR TABLE, LATELY</span><h2>Order history</h2><p>Every order placed from your account, with live status and totals.</p></section>{orders.length ? <div className="orders-list">{orders.map((order) => <OrderCard key={order.id} order={order} />)}</div> : <div className="empty-orders"><span>◌</span><h3>No orders yet</h3><p>When you place an order with Genie, it will be here.</p><Link className="button button-primary" href="/">Start a conversation <Icon name="arrow" size={17} /></Link></div>}</div>}

        {view === "tracking" && <div className="content-page tracking-page">{orderForTrack ? <><section className="tracking-hero"><span className="tracking-orbit">✦</span><div><span className="eyebrow">ORDER #{orderForTrack.id.slice(0, 8).toUpperCase()}</span><h2>{statusLabel(orderForTrack.status)}</h2><p>Your order is updated from the live Twiggy Genie order record.</p></div><span className={`status-pill ${orderForTrack.status}`}>{statusLabel(orderForTrack.status)}</span></section><div className="tracking-grid"><section className="tracking-card"><div className="section-heading"><div><span className="eyebrow">LIVE PROGRESS</span><h3>Order journey</h3></div><button className="refresh-button" onClick={() => void loadTracking(orderForTrack.id)}><Icon name="clock" size={16} /> Refresh status</button></div><TrackingSteps status={orderForTrack.status} /><div className="tracking-updated">Last updated {new Date(orderForTrack.created_at).toLocaleString()}</div></section><section className="tracking-card"><span className="eyebrow">ORDER SUMMARY</span><h3>What’s on the way</h3><div className="order-items">{orderForTrack.items.map((item, index) => <div className="order-item" key={`${item.dish_name}-${index}`}><span className="food-thumb tiny" style={{ backgroundImage: `url(${dishPhotos[index % dishPhotos.length]})` }} /><div><strong>{item.dish_name}</strong><small>Qty {item.quantity}</small></div><b>{money(item.line_total)}</b></div>)}</div><div className="summary-total"><span>Total paid</span><strong>{money(orderForTrack.total)}</strong></div></section></div></> : <div className="empty-orders"><span>◎</span><h3>Tracking details unavailable</h3><p>{error || "This order may not belong to your account, or it may no longer exist."}</p><Link href="/orders" className="button button-outline">Back to orders</Link></div>}</div>}
      </main>
    </div>
  );
}

function RestaurantCards({ restaurants, dishes, onAdd, onSelect, selectedRestaurant }: { restaurants: Restaurant[]; dishes: Dish[]; onAdd: (dish: Dish) => void; onSelect: (restaurant: Restaurant) => void; selectedRestaurant: string }) {
  const restaurant = restaurants.find((item) => item.id === selectedRestaurant) || restaurants[0];
  if (!restaurants.length) return <div className="catalog-empty">No open restaurants matched this profile yet. Try another city or update your preferences.</div>;
  return <div className="discovery-block"><div className="restaurant-strip">{restaurants.map((item, index) => <button type="button" className={item.id === restaurant?.id ? "restaurant-card selected" : "restaurant-card"} key={item.id} onClick={() => onSelect(item)}><div className="restaurant-image" style={{ backgroundImage: `url(${dishPhotos[index % dishPhotos.length]})` }}><span>{Number(item.rating).toFixed(1)} ★</span></div><div className="restaurant-card-copy"><strong>{item.name}</strong><small>{item.cuisine} · {item.delivery_min_minutes}–{item.delivery_max_minutes} min</small></div></button>)}</div>{restaurant && <div className="dish-strip">{dishes.filter((dish) => dish.restaurant_id === restaurant.id).map((dish, index) => <article className="dish-card" id={`dish-${dish.id}`} key={dish.id}><div className="dish-image" style={{ backgroundImage: `url(${dishPhotos[index % dishPhotos.length]})` }}><span className={dish.spice_level === "hot" ? "heat-pill hot" : "heat-pill"}>{dish.spice_level === "hot" ? "🌶 Hot" : dish.spice_level}</span></div><div className="dish-copy"><div><strong>{dish.name}</strong><small>{dish.dietary_classification === "vegetarian" ? "🥬 " : ""}{dish.description.slice(0, 70)}</small></div><div className="dish-card-bottom"><b>{money(dish.price)}</b><button onClick={() => onAdd(dish)} aria-label={`Add ${dish.name}`}><Icon name="plus" size={16} /></button></div></div></article>)}</div>}</div>;
}

function DestinationFields({ latitude, longitude, setLatitude, setLongitude }: { latitude: string; longitude: string; setLatitude: (value: string) => void; setLongitude: (value: string) => void }) {
  return <div className="destination-box"><span className="eyebrow">DELIVERY LOCATION</span><div><label>Latitude<input inputMode="decimal" value={latitude} onChange={(event) => setLatitude(event.target.value)} placeholder="Required for ETA" /></label><label>Longitude<input inputMode="decimal" value={longitude} onChange={(event) => setLongitude(event.target.value)} placeholder="Required for ETA" /></label></div><small>Coordinates are used to calculate the real delivery estimate.</small></div>;
}

function CartPanel({ cart, addresses, preview, previewAddress, setPreviewAddress, busy, budgetApproved, setBudgetApproved, onQuantity, onPreview, onApprove, onDismissPreview, onClose }: { cart: Cart | null; addresses: Account["profile"]["addresses"]; preview: Preview | null; previewAddress: string; setPreviewAddress: (id: string) => void; busy: boolean; budgetApproved: boolean; setBudgetApproved: (value: boolean) => void; onQuantity: (id: string, quantity: number) => void; onPreview: () => void; onApprove: () => void; onDismissPreview: () => void; onClose: () => void }) {
  return <div className="cart-panel"><div className="cart-heading"><div><span className="eyebrow">YOUR ORDER</span><h2>Cart <span>{cart?.items.length || 0}</span></h2></div><button className="cart-close" onClick={onClose} aria-label="Close cart"><Icon name="close" /></button><span className="secure-label">🔒 SECURE CHECKOUT</span></div>{cart?.items.length ? <><div className="cart-lines">{cart.items.map((item, index) => <div className="cart-line" key={item.id}><span className="food-thumb" style={{ backgroundImage: `url(${dishPhotos[index % dishPhotos.length]})` }} /><div className="cart-line-main"><strong>{item.dish.name}</strong><small>{item.dish.cuisine}</small><div className="quantity-control"><button onClick={() => onQuantity(item.id, item.quantity - 1)} aria-label={`Decrease ${item.dish.name}`}>−</button><span>{item.quantity}</span><button onClick={() => onQuantity(item.id, item.quantity + 1)} aria-label={`Increase ${item.dish.name}`}>+</button></div></div><b>{money(item.subtotal)}</b></div>)}</div><div className="cart-address-select"><label htmlFor="cart-address">Deliver to</label><select id="cart-address" value={previewAddress} onChange={(event) => setPreviewAddress(event.target.value)}><option value="">Choose saved address</option>{addresses.map((address) => <option value={address.id} key={address.id}>{address.label} · {address.city}</option>)}</select></div><div className="cart-breakdown"><div><span>Subtotal</span><span>{money(cart.subtotal)}</span></div><div><span>Delivery fee</span><span>{money(cart.delivery_fee)}</span></div><div className="cart-total"><strong>Total</strong><strong>{money(cart.total)}</strong></div></div>{preview ? <div className="preview-card"><button className="preview-close" onClick={onDismissPreview} aria-label="Dismiss preview"><Icon name="close" size={16} /></button><span className="eyebrow">ORDER PREVIEW · REAL BACKEND</span><h3>Review before placing</h3><p>Delivering to {preview.delivery_address.label} · ETA {preview.items[0]?.estimated_delivery.total_eta_minutes ?? "—"} min</p><div className="preview-lines">{preview.items.map((item) => <div key={item.cart_item_id}><span>{item.dish_name} × {item.quantity}</span><b>{money(item.subtotal)}</b></div>)}</div><div className="cart-total preview-total"><strong>Total</strong><strong>{money(preview.total)}</strong></div>{preview.requires_budget_approval && <label className="approval-check"><input type="checkbox" checked={budgetApproved} onChange={(event) => setBudgetApproved(event.target.checked)} />I explicitly approve a total above ₹{Number(preview.budget_approval_threshold).toLocaleString("en-IN")}.</label>}<button className="button button-primary full-button" disabled={busy || (preview.requires_budget_approval && !budgetApproved)} onClick={onApprove}>{busy ? "Placing order…" : "Yes, place this order"}<Icon name="arrow" size={17} /></button><small className="approval-note">This action places the exact preview shown above.</small></div> : <button className="button button-primary full-button preview-button" onClick={onPreview} disabled={busy}>{busy ? "Preparing preview…" : "Preview order"}<Icon name="arrow" size={17} /></button>}<p className="cart-reassure"><Icon name="leaf" size={15} /> Restrictions are rechecked before an order is placed.</p></> : <div className="empty-cart"><div className="empty-bag"><Icon name="bag" size={26} /></div><h3>Your cart is waiting</h3><p>Choose something from the real menu and it’ll appear here.</p><div className="empty-cart-note"><Icon name="spark" size={16} /> Your total updates as you add dishes.</div></div>}{cart?.items.length && !preview ? <p className="cart-reassure"><Icon name="leaf" size={15} /> Restrictions are rechecked before an order is placed.</p> : null}</div>;
}

function OrderCard({ order }: { order: Order }) {
  return <article className="history-card"><div className="history-card-top"><div className="history-order-mark"><Icon name="bag" size={20} /></div><div className="history-meta"><strong>Order #{order.id.slice(0, 8).toUpperCase()}</strong><small>{new Date(order.created_at).toLocaleDateString([], { month: "long", day: "numeric", year: "numeric" })}</small></div><span className={`status-pill ${order.status}`}>{statusLabel(order.status)}</span></div><div className="history-items">{order.items.map((item, index) => <span key={`${item.dish_name}-${index}`}>{item.quantity} × {item.dish_name}</span>)}</div><div className="history-card-bottom"><span>Total <strong>{money(order.total)}</strong></span><Link href={`/tracking/${order.id}`}>Track order <Icon name="arrow" size={15} /></Link></div></article>;
}

function TrackingSteps({ status }: { status: string }) {
  const steps = ["placed", "accepted", "preparing", "out_for_delivery", "delivered"];
  const current = steps.indexOf(status);
  return <div className="tracking-steps">{steps.map((step, index) => <div key={step} className={`tracking-step ${index < current ? "done" : ""} ${index === current ? "current" : ""}`}><span className="step-dot">{index < current ? "✓" : index + 1}</span><div><strong>{statusLabel(step)}</strong><small>{index === current ? "Current status" : index < current ? "Completed" : "Up next"}</small></div>{index < steps.length - 1 && <i className="step-connector" />}</div>)}</div>;
}

function statusLabel(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (char) => char.toUpperCase());
}
