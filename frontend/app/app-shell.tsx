"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname, useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, getToken, money, type Account, type Cart, type Dish, type DishDiscoveryResponse, type FavoriteDish, type FavoriteRestaurant, type FavoritesResponse, type GenieReply, type LLMConfig, type LLMProvider, type Order, type Preview, type RecommendationFeedbackAction, type RecommendationFeedbackEntry, type RecommendationFeedbackResponse, type RecommendationResponse, type Restaurant, type RestaurantDiscoveryResponse } from "./lib/api";
import { discoveryMessage, restaurantDiscoveryMessage } from "./lib/discovery-message.mjs";

type View = "chat" | "profile" | "orders" | "tracking";
type ChatMessage = { role: "user" | "assistant"; content: string; time: string; trace?: GenieReply["trace"]; preview?: Preview | null; orderId?: string | null; llm_provider?: string | null; llm_model?: string | null };
type Conversation = { id: string; title: string; updated: string };

function isRestaurantDiscoveryRequest(message: string): boolean {
  const value = message.toLowerCase();
  if (/\b(add|order|buy|checkout|place|confirm|track|cancel|remove|delete|increase|decrease|update)\b/.test(value)) return false;
  return /\b(restaurant|restaurants|restorent|restraunt|resturant|restro|restros|eatery|eateries|places? to eat)\b/.test(value);
}

function isDiscoveryRequest(message: string): boolean {
  const value = message.toLowerCase();
  if (/\b(add|order|buy|checkout|place|confirm|track|cancel|remove|delete|increase|decrease|update)\b/.test(value)) return false;
  if (isRestaurantDiscoveryRequest(message)) return true;
  return /\b(find|show|search|recommend|suggest|give me|looking for|something|any|available|under|below|less than|at most|up to|within|arriving|rated|rating|without|no |spicy|hot|mild|veg|vegetarian|jain|eggetarian|food|meal|fish curry|chicken curry|biryani|fried rice|paneer|dosa|idli|momos|noodles|pizza|burger|kebab|tikka|samosa|chaat|paratha|naan|pasta|salad|dal|curry)\b/.test(value);
}

function newConversationId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function FoodImage({ name, src, className, alt, kind = "dish" }: { name: string; src?: string | null; className: string; alt: string; kind?: "dish" | "restaurant" }) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const failed = !src || failedSrc === src;
  const dishTone = /biryani/i.test(name) ? (/\bveg(?:etarian)?\b/i.test(name) ? "veg-biryani" : "chicken-biryani") : /paneer butter masala/i.test(name) ? "paneer" : /dosa/i.test(name) ? "dosa" : "dish";
  return <div className={`${className} image-frame ${failed ? "image-fallback" : ""}`} role="img" aria-label={alt || name}>
    {failed ? <div className={`image-illustration ${kind === "restaurant" ? "restaurant-illustration" : `dish-illustration ${dishTone}`}`} aria-hidden="true"><svg viewBox="0 0 120 82" focusable="false"><ellipse cx="60" cy="67" rx="43" ry="8" className="illustration-shadow"/><ellipse cx="60" cy="51" rx="43" ry="24" className="illustration-plate"/>{kind === "restaurant" ? <><path d="M38 39h44v25H38zM45 32h30v7H45zM34 64h52" className="illustration-detail"/><path d="M48 39v13m12-13v13m12-13v13" className="illustration-window"/></> : dishTone === "dosa" ? <><path d="M32 53c2-19 12-31 29-31s29 12 32 31c-18 8-43 8-61 0Z" className="illustration-dosa"/><circle cx="42" cy="58" r="8" className="illustration-chutney"/><circle cx="78" cy="59" r="8" className="illustration-sambar"/></> : <><ellipse cx="60" cy="49" rx="32" ry="16" className="illustration-food"/>{dishTone === "paneer" ? <><rect x="43" y="39" width="12" height="10" rx="2" className="illustration-paneer"/><rect x="60" y="48" width="13" height="9" rx="2" className="illustration-paneer"/><rect x="71" y="38" width="9" height="8" rx="2" className="illustration-paneer"/></> : <><path d="M40 46h3m4 8h3m2-13h3m3 11h3m5-11h3m1 14h3m4-11h3m4 5h3m-44 8h3" className="illustration-rice"/><path d="M48 42h7v5h-7zm17 7h7v5h-7z" className="illustration-meat"/><circle cx="56" cy="52" r="3" className="illustration-veg"/><circle cx="77" cy="45" r="3" className="illustration-veg"/></>}</>}</svg><span>{kind === "restaurant" ? "Restaurant" : name}</span></div> : <Image className="image-content" src={src!} alt={alt} width={900} height={600} unoptimized onError={() => setFailedSrc(src!)} />}
  </div>;
}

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
  const [recommendations, setRecommendations] = useState<RecommendationResponse | null>(null);
  const [recommendationsState, setRecommendationsState] = useState<"loading" | "ready" | "error">("loading");
  const [favoriteDishes, setFavoriteDishes] = useState<FavoriteDish[]>([]);
  const [favoriteRestaurants, setFavoriteRestaurants] = useState<FavoriteRestaurant[]>([]);
  const [feedbackEntries, setFeedbackEntries] = useState<RecommendationFeedbackEntry[]>([]);
  const [favoritePending, setFavoritePending] = useState<string[]>([]);
  const [feedbackPending, setFeedbackPending] = useState<string[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [trackedOrder, setTrackedOrder] = useState<Order | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewAddress, setPreviewAddress] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [locationStatus, setLocationStatus] = useState("");
  const [locationAddress, setLocationAddress] = useState("");
  const [locationCity, setLocationCity] = useState("");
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
  const [llmConfig, setLlmConfig] = useState<LLMConfig | null>(null);
  const [llmProviders, setLlmProviders] = useState<LLMProvider[]>([]);
  const [llmTestStatus, setLlmTestStatus] = useState("");

  const loadCart = useCallback(async (auth: string) => {
    const next = await api<Cart>("/api/cart", auth);
    setCart(next);
    return next;
  }, []);

  const loadCatalog = useCallback(async (auth: string, city: string | null, currentDiet: string, destinationLatitude?: string, destinationLongitude?: string) => {
    if (!city) return;
    const dietary = currentDiet === "veg" || currentDiet === "jain" ? "vegetarian" : currentDiet === "eggetarian" ? "eggetarian" : undefined;
    const params = new URLSearchParams({ city, is_open: "true", limit: "8" });
    if (dietary) params.set("dietary_classification", dietary);
    if (destinationLatitude && destinationLongitude) {
      params.set("destination_latitude", destinationLatitude);
      params.set("destination_longitude", destinationLongitude);
    }
    try {
      const found = await api<Restaurant[]>(`/api/restaurants?${params.toString()}`, auth);
      setRestaurants(found);
      if (found.length) {
        const restaurant = found[0];
        setSelectedRestaurant(restaurant.id);
        const menu = await api<{ dishes: Dish[] }>(`/api/restaurants/${restaurant.id}/menu`, auth);
        setDishes(menu.dishes.filter((dish) => dish.is_available && dish.orderable).slice(0, 6));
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
    setRecommendationsState("loading");
    void api<RecommendationResponse>("/api/recommendations/me", auth)
      .then((result) => { setRecommendations(result); setRecommendationsState("ready"); })
      .catch(() => { setRecommendations(null); setRecommendationsState("error"); });
    void Promise.all([
      api<FavoritesResponse>("/api/favorites/me", auth),
      api<{ feedback: RecommendationFeedbackEntry[] }>("/api/recommendations/feedback/me", auth),
    ]).then(([favorites, feedback]) => {
      setFavoriteDishes(favorites.dishes);
      setFavoriteRestaurants(favorites.restaurants);
      setFeedbackEntries(feedback.feedback);
    }).catch((caught) => {
      if (caught instanceof ApiError && caught.status === 401) {
        window.localStorage.removeItem("twiggy_token");
        router.replace("/login");
      } else {
        setNotice("Some saved recommendation preferences could not be loaded. You can retry after refreshing.");
      }
    });
    void api<{ location: { latitude: number; longitude: number; address: string | null; city: string | null } | null }>("/api/location/current", auth)
      .then(({ location }) => {
        if (location) {
          setLatitude(String(location.latitude));
          setLongitude(String(location.longitude));
          setLocationAddress(location.address || "");
          setLocationCity(location.city || "");
          setLocationStatus(location.address ? `Location detected successfully: ${location.address}` : "Location detected successfully.");
        }
      }).catch(() => {});
    void Promise.all([
      api<LLMConfig>("/api/llm/config", auth),
      api<{ providers: LLMProvider[] }>("/api/llm/status", auth),
    ]).then(([config, status]) => { setLlmConfig(config); setLlmProviders(status.providers); }).catch(() => {});
    const activeId = window.localStorage.getItem("twiggy_conversation_id") || newConversationId();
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

  useEffect(() => {
    if (token && account && latitude && longitude) {
      void loadCatalog(token, locationCity || account.profile.city, account.profile.diet, latitude, longitude);
    }
  }, [account, latitude, loadCatalog, locationCity, longitude, token]);

  const navItems = [
    { href: "/", label: "Genie chat", icon: "chat" },
    { href: "/orders", label: "Your orders", icon: "bag" },
    { href: "/profile", label: "Preferences", icon: "user" },
  ];
  const currentTitle = view === "chat" ? "Your food, figured out." : view === "profile" ? "Your preferences" : view === "orders" ? "Your orders" : "Order tracking";
  const cartCount = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;

  function beginConversation() {
    const id = newConversationId();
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
      if (isRestaurantDiscoveryRequest(text)) {
        const discovery = await api<RestaurantDiscoveryResponse>(
          `/api/restaurants/search?query=${encodeURIComponent(text)}`,
          token,
        );
        setRestaurants(discovery.results);
        if (discovery.results.length > 0) {
          const first = discovery.results[0];
          setSelectedRestaurant(first.id);
          try {
            const menu = await api<{ dishes: Dish[] }>(`/api/restaurants/${first.id}/menu`, token);
            setDishes(menu.dishes.filter((dish) => dish.is_available && dish.orderable).slice(0, 6));
          } catch {
            setDishes([]);
          }
        } else {
          setSelectedRestaurant("");
          setDishes([]);
        }
        const assistantMessage: ChatMessage = {
          role: "assistant",
          content: restaurantDiscoveryMessage(discovery),
          time: new Date().toISOString(),
        };
        persistMessages([...withUser, assistantMessage]);
        return;
      }
      if (isDiscoveryRequest(text)) {
        const discovery = await api<DishDiscoveryResponse>(
          `/api/dishes/search?query=${encodeURIComponent(text)}`,
          token,
        );
        const matchedRestaurants = Array.from(
          new Map(discovery.results.map(({ restaurant }) => [restaurant.id, restaurant])).values(),
        );
        setRestaurants(matchedRestaurants);
        setDishes(discovery.results.map(({ dish }) => dish));
        setSelectedRestaurant(matchedRestaurants[0]?.id || "");
        const responseText = discoveryMessage(discovery);
        const assistantMessage: ChatMessage = {
          role: "assistant",
          content: responseText,
          time: new Date().toISOString(),
        };
        persistMessages([...withUser, assistantMessage]);
        return;
      }
      const reply = await api<GenieReply>("/api/genie/chat", token, { method: "POST", body: JSON.stringify({ conversation_id: conversationId, message: text }) });
      if (reply.llm_provider && llmConfig && reply.llm_provider !== llmConfig.provider) {
        setNotice(`Primary provider unavailable; Genie used ${reply.llm_provider} (${reply.llm_model}).`);
      }
      const assistantMessage: ChatMessage = { role: "assistant", content: reply.message, time: new Date().toISOString(), trace: reply.trace, preview: reply.preview, orderId: reply.order_id, llm_provider: reply.llm_provider, llm_model: reply.llm_model };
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
      const message = caught instanceof Error ? caught.message : "Couldn't add that dish.";
      setError(message.includes("A cart can contain dishes from only one restaurant")
        ? "Your cart already has items from another restaurant. Remove those items before adding this dish."
        : message);
    }
  }

  function setPending(setter: (value: string[] | ((current: string[]) => string[])) => void, key: string, pending: boolean) {
    setter((current) => pending ? [...new Set([...current, key])] : current.filter((item) => item !== key));
  }

  function handleActionFailure(caught: unknown, fallback: string) {
    if (caught instanceof ApiError && caught.status === 401) {
      window.localStorage.removeItem("twiggy_token");
      router.replace("/login");
      return;
    }
    setError(caught instanceof Error ? caught.message : fallback);
  }

  async function toggleDishFavorite(item: { id: string; name: string; restaurant_id: string; restaurant_name: string; price: string | number; cuisine: string }) {
    if (!token) return;
    const key = `dish:${item.id}`;
    if (favoritePending.includes(key)) return;
    const previous = favoriteDishes;
    const existing = previous.some((favorite) => favorite.dish_id === item.id);
    setPending(setFavoritePending, key, true);
    setFavoriteDishes(existing ? previous.filter((favorite) => favorite.dish_id !== item.id) : [{ favorite_id: `pending-${item.id}`, dish_id: item.id, dish_name: item.name, restaurant_id: item.restaurant_id, restaurant_name: item.restaurant_name, price: item.price, cuisine: item.cuisine, created_at: new Date().toISOString() }, ...previous]);
    try {
      if (existing) await api<void>(`/api/favorites/dishes/${item.id}`, token, { method: "DELETE" });
      else {
        const favorite = await api<FavoriteDish>(`/api/favorites/dishes/${item.id}`, token, { method: "PUT" });
        setFavoriteDishes((current) => [favorite, ...current.filter((entry) => entry.dish_id !== item.id)]);
      }
      setNotice(existing ? `${item.name} removed from favourites.` : `${item.name} saved to favourites.`);
    } catch (caught) {
      setFavoriteDishes(previous);
      handleActionFailure(caught, "Couldn't update that favourite.");
    } finally { setPending(setFavoritePending, key, false); }
  }

  async function toggleRestaurantFavorite(item: { id: string; name: string; city: string; cuisine: string; rating: string | number }) {
    if (!token) return;
    const key = `restaurant:${item.id}`;
    if (favoritePending.includes(key)) return;
    const previous = favoriteRestaurants;
    const existing = previous.some((favorite) => favorite.restaurant_id === item.id);
    setPending(setFavoritePending, key, true);
    setFavoriteRestaurants(existing ? previous.filter((favorite) => favorite.restaurant_id !== item.id) : [{ favorite_id: `pending-${item.id}`, restaurant_id: item.id, restaurant_name: item.name, city: item.city, cuisine: item.cuisine, rating: item.rating, created_at: new Date().toISOString() }, ...previous]);
    try {
      if (existing) await api<void>(`/api/favorites/restaurants/${item.id}`, token, { method: "DELETE" });
      else {
        const favorite = await api<FavoriteRestaurant>(`/api/favorites/restaurants/${item.id}`, token, { method: "PUT" });
        setFavoriteRestaurants((current) => [favorite, ...current.filter((entry) => entry.restaurant_id !== item.id)]);
      }
      setNotice(existing ? `${item.name} removed from favourites.` : `${item.name} saved to favourites.`);
    } catch (caught) {
      setFavoriteRestaurants(previous);
      handleActionFailure(caught, "Couldn't update that restaurant favourite.");
    } finally { setPending(setFavoritePending, key, false); }
  }

  async function updateRecommendationFeedback(dishId: string, dishName: string, action: RecommendationFeedbackAction | null) {
    if (!token) return;
    const key = `feedback:${dishId}`;
    if (feedbackPending.includes(key)) return;
    const previous = feedbackEntries;
    setPending(setFeedbackPending, key, true);
    setFeedbackEntries(action ? [{ dish_id: dishId, dish_name: dishName, action, updated_at: new Date().toISOString() }, ...previous.filter((entry) => entry.dish_id !== dishId)] : previous.filter((entry) => entry.dish_id !== dishId));
    try {
      if (action) {
        const saved = await api<RecommendationFeedbackResponse>(`/api/recommendations/feedback/${dishId}`, token, { method: "PUT", body: JSON.stringify({ action }) });
        setFeedbackEntries((current) => [{ dish_id: saved.dish_id, dish_name: dishName, action: saved.action, updated_at: saved.updated_at }, ...current.filter((entry) => entry.dish_id !== dishId)]);
        if (action === "dismiss") setRecommendations((current) => current ? { ...current, recommendations: current.recommendations.filter((entry) => entry.result.dish.id !== dishId) } : current);
      } else {
        await api<void>(`/api/recommendations/feedback/${dishId}`, token, { method: "DELETE" });
        void api<RecommendationResponse>("/api/recommendations/me", token).then((result) => { setRecommendations(result); setRecommendationsState("ready"); }).catch(() => {});
      }
      setNotice(action === null ? "Recommendation feedback cleared." : action === "dismiss" ? "Recommendation dismissed." : "Recommendation feedback saved.");
    } catch (caught) {
      setFeedbackEntries(previous);
      handleActionFailure(caught, "Couldn't save recommendation feedback.");
    } finally { setPending(setFeedbackPending, key, false); }
  }

  async function selectRestaurant(restaurant: Restaurant) {
    if (!token) return;
    setSelectedRestaurant(restaurant.id);
    try {
      const menu = await api<{ dishes: Dish[] }>(`/api/restaurants/${restaurant.id}/menu`, token);
      setDishes(menu.dishes.filter((dish) => dish.is_available && dish.orderable).slice(0, 6));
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
      setError("Detect or set your delivery location so Twiggy Genie can estimate the route.");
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

  async function saveLLMConfig() {
    if (!token || !llmConfig) return;
    setBusy(true);
    setLlmTestStatus("");
    try {
      const saved = await api<LLMConfig>("/api/llm/config", token, {
        method: "PUT", body: JSON.stringify({ mode: llmConfig.mode, provider: llmConfig.provider }),
      });
      setLlmConfig(saved);
      setNotice("Genie provider settings saved.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn't save provider settings.");
    } finally { setBusy(false); }
  }

  async function testLLMProvider(provider: string) {
    if (!token) return;
    setLlmTestStatus(`Testing ${provider}â€¦`);
    try {
      const result = await api<{ model: string; duration_ms: number }>(`/api/llm/providers/${provider}/test`, token, { method: "POST" });
      setLlmProviders((current) => current.map((item) => item.provider === provider ? { ...item, tool_calling: true, status: "connected" } : item));
      setLlmTestStatus(`Connected: ${provider} Â· ${result.model} (${result.duration_ms} ms)`);
    } catch (caught) {
      setLlmProviders((current) => current.map((item) => item.provider === provider ? { ...item, tool_calling: false, status: "unavailable" } : item));
      setLlmTestStatus(caught instanceof Error ? caught.message : `${provider} connection failed.`);
    }
  }

  function useCurrentLocation() {
    const auth = token;
    if (!auth) {
      setLocationStatus("Sign in to save a delivery location.");
      return;
    }
    if (!navigator.geolocation) {
      setLocationStatus("Location is unavailable here. Open Twiggy Genie on localhost or through HTTPS.");
      return;
    }
    setLocationStatus("Detecting locationâ€¦");
    navigator.geolocation.getCurrentPosition(
      async ({ coords, timestamp }) => {
        const detectedLatitude = Number(coords.latitude.toFixed(6));
        const detectedLongitude = Number(coords.longitude.toFixed(6));
        setLatitude(String(detectedLatitude));
        setLongitude(String(detectedLongitude));
        setLocationCity("");
        try {
          await api("/api/location/detect", auth, { method: "POST", body: JSON.stringify({ latitude: detectedLatitude, longitude: detectedLongitude, accuracy_m: coords.accuracy, captured_at: new Date(timestamp).toISOString() }) });
          const result = await api<{ found: boolean; address: { label: string; city: string | null } | null }>("/api/location/reverse-geocode", auth, { method: "POST", body: JSON.stringify({ latitude: detectedLatitude, longitude: detectedLongitude }) });
          setLocationAddress(result.address?.label || "");
          setLocationCity(result.address?.city || "");
          setLocationStatus(result.found && result.address
            ? `Location detected successfully: ${result.address.label}`
            : "Location detected successfully. Address lookup unavailable; distance estimates will still use your location.");
          await loadCatalog(auth, result.address?.city || account?.profile.city || null, diet, String(detectedLatitude), String(detectedLongitude));
        } catch (caught) {
          setLocationStatus(caught instanceof Error ? caught.message : "Unable to save your delivery location.");
        }
      },
      (error) => {
        setLocationStatus(error.code === error.PERMISSION_DENIED
          ? "Location permission denied. Allow access in browser settings, then retry."
          : error.code === error.POSITION_UNAVAILABLE
            ? "Unable to fetch location. Check device location services and retry."
            : "Location request timed out. Please retry location detection.");
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 },
    );
  }

  async function saveLocationAddress() {
    if (!token) return;
    try {
      if (!latitude || !longitude || !Number.isFinite(Number(latitude)) || !Number.isFinite(Number(longitude))) {
        if (!locationAddress.trim()) {
          setLocationStatus("Enter a delivery address or detect your location first.");
          return;
        }
        setLocationStatus("Finding that delivery addressâ€¦");
        const result = await api<{ found: boolean; location: { latitude: number; longitude: number; address: string | null; city: string | null } | null }>("/api/location/lookup", token, { method: "POST", body: JSON.stringify({ address: locationAddress.trim() }) });
        if (!result.found || !result.location) {
          setLocationStatus("Could not find that address. Add a city or postal code and try again.");
          return;
        }
        setLatitude(String(result.location.latitude));
        setLongitude(String(result.location.longitude));
        setLocationAddress(result.location.address || locationAddress.trim());
        setLocationCity(result.location.city || "");
        setLocationStatus(`Delivery location saved: ${result.location.address || locationAddress.trim()}`);
        return;
      }
      await api("/api/location/update", token, { method: "PUT", body: JSON.stringify({
        latitude: Number(latitude), longitude: Number(longitude), address: locationAddress || null,
      }) });
      setLocationStatus("Delivery address saved.");
    } catch (caught) {
      setLocationStatus(caught instanceof Error ? caught.message : "Could not save the delivery address.");
    }
  }

  async function addAddress(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    try {
      const address = await api<Account["profile"]["addresses"][number]>("/api/users/me/addresses", token, { method: "POST", body: JSON.stringify({ label: form.get("label"), recipient_name: form.get("recipient_name"), line1: form.get("line1"), city: form.get("address_city"), state: form.get("state"), postal_code: form.get("postal_code") }) });
      setAccount((current) => current ? { ...current, profile: { ...current.profile, addresses: [...current.profile.addresses, address] } } : current);
      setPreviewAddress(address.id);
      setNotice("Delivery address saved.");
      formElement.reset();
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

  const catalogHeading = restaurants.some((item) => item.source_type === "synthetic") || dishes.some((item) => item.source_type === "synthetic")
    ? "Restaurants in your development catalog"
    : "Dishes around you";

  if (loading) return <div className="app-loading"><span className="spinner" /> Preparing your tableâ€¦</div>;
  if (!token || !account) return <main className="welcome-screen"><Logo /><div className="welcome-card"><div className="welcome-illustration">ðŸœ</div><span className="eyebrow">MEET YOUR FOOD COMPANION</span><h1>Good food finds<br />its way to you.</h1><p>Chat naturally, explore real menus, and stay in control at checkout.</p><div className="welcome-actions"><Link className="button button-primary" href="/signup">Create account <Icon name="arrow" size={18} /></Link><Link className="button button-quiet" href="/login">Sign in</Link></div><small>Menus and prices come from your connected Twiggy Genie backend.</small></div></main>;

  return (
    <div className="app-frame">
      <aside className="sidebar">
        <Logo />
        <button className="new-chat" onClick={beginConversation}><Icon name="plus" size={17} /> New conversation</button>
        <p className="side-label">WORKSPACE</p>
        <nav className="side-nav">{navItems.map((item) => <Link key={item.href} href={item.href} className={pathname === item.href ? "active" : ""}><Icon name={item.icon} size={18} />{item.label}</Link>)}</nav>
        <div className="conversation-list"><p className="side-label">RECENT CHATS</p>{conversations.length ? conversations.slice(0, 5).map((item) => <button key={item.id} className={conversationId === item.id ? "conversation active" : "conversation"} onClick={() => { setConversationId(item.id); setMessages(JSON.parse(window.localStorage.getItem(`twiggy_messages_${item.id}`) || "[]") as ChatMessage[]); window.localStorage.setItem("twiggy_conversation_id", item.id); setPreview(null); }}>{item.title}</button>) : <p className="side-empty">Your conversations will show up here.</p>}</div>
        <div className="sidebar-bottom"><div className="side-help"><span className="help-icon"><Icon name="leaf" size={18} /></span><div><strong>Thoughtful by design</strong><small>Your food preferences guide every suggestion.</small></div></div><Link href="/profile" className="side-profile"><span className="avatar">{(account.profile.full_name || account.email).slice(0, 1).toUpperCase()}</span><span className="side-profile-copy"><strong>{account.profile.full_name || account.email.split("@")[0]}</strong><small>{account.profile.city || "Your account"}</small></span><span className="more-dots">Â·Â·Â·</span></Link></div>
      </aside>

      <main className="main-area">
        <header className="topbar"><div className="mobile-logo"><Logo /></div><div><p className="top-kicker">{view === "chat" ? "YOUR PERSONAL FOOD ASSISTANT" : "YOUR TWIGGY GENIE ACCOUNT"}</p><h1>{currentTitle}</h1></div><div className="top-actions"><span className="city-chip"><Icon name="pin" size={15} />{account.profile.city || "Choose your city"}</span><Link className="icon-button" href="/orders" aria-label="Order history"><Icon name="clock" /></Link><button className="mobile-cart-button" onClick={() => setMobileCart((value) => !value)}><Icon name="bag" size={18} /><span>{cartCount}</span></button></div></header>
        {(error || notice) && <div className={error ? "notice-bar error" : "notice-bar success"} role={error ? "alert" : "status"}>{error || notice}<button aria-label="Dismiss" onClick={() => { setError(""); setNotice(""); }}><Icon name="close" size={15} /></button></div>}

        {view === "chat" && <div className="chat-layout">
          <section className="chat-column">
            {messages.length === 0 ? <div className="chat-empty">
              <div className="genie-orb"><span>âœ³</span><i>âœ¦</i></div>
              <span className="eyebrow">YOUR NEXT MEAL STARTS HERE</span>
              <h2>Tell me what sounds<br />good today.</h2>
              <p>Share a craving, your budget, or ingredients to avoid. Iâ€™ll look at real menus around {account.profile.city || "you"}.</p>
              <div className="prompt-grid">{["Something spicy under â‚¹300", "Comfort food, vegetarian", "A quick lunch with no peanuts"].map((prompt) => <button key={prompt} className="prompt-card" onClick={() => setDraft(prompt)}><span>âœ§</span>{prompt}<Icon name="arrow" size={16} /></button>)}</div>
            </div> : <div className="message-feed">{messages.map((message, index) => { const content = revealing?.time === message.time ? revealing.content : message.content; return <article key={`${message.time}-${index}`} className={`message-row ${message.role}`}><div className="message-avatar">{message.role === "assistant" ? <span className="mini-genie">âœ³</span> : (account.profile.full_name || account.email).slice(0, 1).toUpperCase()}</div><div className="message-body"><div className="message-meta"><strong>{message.role === "assistant" ? "Genie" : "You"}</strong>{message.role === "assistant" && message.llm_provider && <small className="message-model">{message.llm_provider} Â· {message.llm_model}</small>}<span>{new Date(message.time).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</span></div><div className="message-text">{content.split("\n").map((line, lineIndex) => <p key={lineIndex}>{line}</p>)}{revealing?.time === message.time && <span className="stream-caret" aria-label="Genie is responding" />}</div>{message.trace && message.trace.length > 0 && <details className="trace-panel"><summary><span className="trace-pulse" /> {message.trace.length} backend tool calls <span>View trace</span></summary><div className="trace-list">{message.trace.map((trace, traceIndex) => <div key={`${trace.tool}-${traceIndex}`}><span className="trace-index">0{traceIndex + 1}</span><div><strong>{trace.tool}</strong><small>{trace.result}</small></div><span className="trace-done">âœ“</span></div>)}</div></details>}{message.orderId && <Link className="inline-order-link" href={`/tracking/${message.orderId}`}>Track order <Icon name="arrow" size={15} /></Link>}</div></article>; })}{busy && !revealing && <div className="thinking-row"><span className="mini-genie">âœ³</span><div><strong>Genie is thinking</strong><span className="thinking-dots"><i /><i /><i /></span></div></div>}<div className="recommendations-heading"><div><span className="eyebrow">FROM THE MENU</span><h3>{catalogHeading}</h3></div><span className="live-tag"><i /> DEVELOPMENT CATALOG</span></div><RestaurantCards restaurants={restaurants.slice(0, 6)} dishes={dishes} onAdd={addDish} onSelect={(restaurant) => void selectRestaurant(restaurant)} selectedRestaurant={selectedRestaurant} /></div>}
            {messages.length > 0 && <div className="chat-catalog"><div className="recommendations-heading"><div><span className="eyebrow">FROM THE MENU</span><h3>{catalogHeading}</h3></div><span className="live-tag"><i /> DEVELOPMENT CATALOG</span></div><RestaurantCards restaurants={restaurants.slice(0, 6)} dishes={dishes} onAdd={addDish} onSelect={(restaurant) => void selectRestaurant(restaurant)} selectedRestaurant={selectedRestaurant} /></div>}
            <RecommendationSection response={recommendations} state={recommendationsState} onAdd={addDish} favoriteDishes={favoriteDishes} favoriteRestaurants={favoriteRestaurants} feedbackEntries={feedbackEntries} favoritePending={favoritePending} feedbackPending={feedbackPending} onToggleDishFavorite={toggleDishFavorite} onToggleRestaurantFavorite={toggleRestaurantFavorite} onFeedback={updateRecommendationFeedback} />
            <form className="composer" onSubmit={(event) => void sendChat(event)}><div className="composer-top"><span><Icon name="spark" size={15} /> Genie can help with cravings, changes, and tracking</span><span>â†µ Send</span></div><textarea value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Tell Genie what youâ€™re in the mood forâ€¦" rows={2} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void sendChat(); } }} /><div className="composer-bottom"><span>Diet-aware Â· Real menu prices Â· Approval required</span><button className="send-button" type="submit" disabled={busy || !draft.trim()} aria-label="Send message"><Icon name="send" size={18} /></button></div></form>
          </section>
          <aside className={mobileCart ? "cart-column show-mobile" : "cart-column"}><DestinationFields latitude={latitude} longitude={longitude} setLatitude={setLatitude} setLongitude={setLongitude} locationStatus={locationStatus} locationAddress={locationAddress} setLocationAddress={setLocationAddress} onUseLocation={useCurrentLocation} onSaveAddress={saveLocationAddress} /><CartPanel cart={cart} addresses={account.profile.addresses} preview={preview} previewAddress={previewAddress} setPreviewAddress={setPreviewAddress} busy={busy} budgetApproved={budgetApproved} setBudgetApproved={setBudgetApproved} onQuantity={changeQuantity} onPreview={createPreview} onApprove={approvePreview} onDismissPreview={() => setPreview(null)} onClose={() => setMobileCart(false)} /></aside>
        </div>}

        {view === "profile" && <div className="content-page"><section className="page-intro"><span className="eyebrow">MAKE IT PERSONAL</span><h2>Your preferences,<br />your kind of good.</h2><p>Genie uses these settings to narrow real menus and keep suggestions aligned with what matters to you.</p></section><div className="settings-grid"><form className="settings-card" onSubmit={(event) => void saveProfile(event)}><div className="settings-card-heading"><span className="settings-icon mint"><Icon name="leaf" /></span><div><h3>Food preferences</h3><p>Used for restaurant search and safety checks.</p></div></div><label>Dietary preference<select value={diet} onChange={(event) => setDiet(event.target.value as Account["profile"]["diet"])}><option value="veg">Vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option><option value="nonveg">Non vegetarian</option></select></label><label>Allergens and ingredients to avoid<input value={allergensText} onChange={(event) => setAllergensText(event.target.value)} placeholder="Peanuts, shellfishâ€¦" /><small>Separate entries with commas. Unknown dish allergen data is treated carefully.</small></label><label>Usual food budget<div className="input-with-prefix"><span>â‚¹</span><input type="number" min="0" value={budget} onChange={(event) => setBudget(event.target.value)} /></div></label><button className="button button-primary" disabled={busy}>Save preferences <Icon name="arrow" size={17} /></button></form><div className="settings-card address-card"><div className="settings-card-heading"><span className="settings-icon peach"><Icon name="pin" /></span><div><h3>Delivery addresses</h3><p>Saved addresses available to Genie.</p></div></div>{account.profile.addresses.length ? account.profile.addresses.map((address) => <div className="address-line" key={address.id}><span className="address-pin">âŒ‚</span><div><strong>{address.label}</strong><small>{address.line1}{address.line2 ? `, ${address.line2}` : ""}, {address.city}</small></div><span className="address-check">âœ“</span></div>) : <div className="empty-note">No addresses saved yet. Add one so Genie can prepare a checkout preview.</div>}<form className="address-form" onSubmit={(event) => void addAddress(event)}><strong>Add an address</strong><div className="address-form-grid"><label>Label<input name="label" required placeholder="Home" /></label><label>Recipient<input name="recipient_name" required placeholder="Your name" /></label><label className="wide">Street address<input name="line1" required placeholder="Apartment and street" /></label><label>City<input name="address_city" required defaultValue={account.profile.city || ""} /></label><label>State<input name="state" required placeholder="Karnataka" /></label><label>Postal code<input name="postal_code" required placeholder="560001" /></label></div><button className="button button-outline" disabled={busy}>Save address</button></form></div><section className="settings-card llm-settings-card"><div className="settings-card-heading"><span className="settings-icon mint"><Icon name="spark" /></span><div><h3>Genie language model</h3><p>Choose a server-enabled provider. Credentials stay on the backend.</p></div></div>{llmConfig ? <><label>Selection mode<select value={llmConfig.mode} onChange={(event) => setLlmConfig({ ...llmConfig, mode: event.target.value as LLMConfig["mode"] })}><option value="auto">Automatic with fallback</option><option value="manual">Manual provider</option></select></label><label>Provider<select value={llmConfig.provider} onChange={(event) => setLlmConfig({ ...llmConfig, provider: event.target.value })}>{llmProviders.map((item) => <option key={item.provider} value={item.provider} disabled={!item.tool_calling}>{item.provider} Â· {item.status === "connected" ? item.model : item.configured ? "test required" : "not configured"}</option>)}</select></label><p className="llm-current">Current configured model: <strong>{llmConfig.provider} Â· {llmConfig.model || "not configured"}</strong></p><div className="llm-status-list">{llmProviders.map((item) => <div key={item.provider}><span>{item.provider} Â· {item.model || "no model set"}</span><small>{item.status === "not_configured" ? "Not configured" : item.status === "connected" ? "Connected" : item.status === "unavailable" ? "Connection failed" : "Not tested"}</small><button type="button" className="button button-quiet" disabled={!item.configured} onClick={() => void testLLMProvider(item.provider)}>Test</button></div>)}</div><button className="button button-primary" disabled={busy || !llmProviders.find((item) => item.provider === llmConfig.provider)?.tool_calling} onClick={() => void saveLLMConfig()}>Save model settings <Icon name="arrow" size={17} /></button>{llmTestStatus && <p role="status" className="llm-test-status">{llmTestStatus}</p>}</> : <p>Loading provider settingsâ€¦</p>}</section></div></div>}

        {view === "orders" && <div className="content-page"><section className="page-intro order-intro"><span className="eyebrow">YOUR TABLE, LATELY</span><h2>Order history</h2><p>Every order placed from your account, with live status and totals.</p></section>{orders.length ? <div className="orders-list">{orders.map((order) => <OrderCard key={order.id} order={order} />)}</div> : <div className="empty-orders"><span>â—Œ</span><h3>No orders yet</h3><p>When you place an order with Genie, it will be here.</p><Link className="button button-primary" href="/">Start a conversation <Icon name="arrow" size={17} /></Link></div>}</div>}

        {view === "tracking" && <div className="content-page tracking-page">{orderForTrack ? <><section className="tracking-hero"><span className="tracking-orbit">âœ¦</span><div><span className="eyebrow">ORDER #{orderForTrack.id.slice(0, 8).toUpperCase()}</span><h2>{statusLabel(orderForTrack.status)}</h2><p>Your order is updated from the live Twiggy Genie order record.</p></div><span className={`status-pill ${orderForTrack.status}`}>{statusLabel(orderForTrack.status)}</span></section><div className="tracking-grid"><section className="tracking-card"><div className="section-heading"><div><span className="eyebrow">LIVE PROGRESS</span><h3>Order journey</h3></div><button className="refresh-button" onClick={() => void loadTracking(orderForTrack.id)}><Icon name="clock" size={16} /> Refresh status</button></div><TrackingSteps status={orderForTrack.status} /><div className="tracking-updated">Last updated {new Date(orderForTrack.created_at).toLocaleString()}</div></section><section className="tracking-card"><span className="eyebrow">ORDER SUMMARY</span><h3>Whatâ€™s on the way</h3><div className="order-items">{orderForTrack.items.map((item, index) => <div className="order-item" key={`${item.dish_name}-${index}`}><span className="food-thumb tiny" /><div><strong>{item.dish_name}</strong><small>Qty {item.quantity}</small></div><b>{money(item.line_total)}</b></div>)}</div><div className="summary-total"><span>Total paid</span><strong>{money(orderForTrack.total)}</strong></div></section></div></> : <div className="empty-orders"><span>â—Ž</span><h3>Tracking details unavailable</h3><p>{error || "This order may not belong to your account, or it may no longer exist."}</p><Link href="/orders" className="button button-outline">Back to orders</Link></div>}</div>}
      </main>
    </div>
  );
}

function RecommendationSection({ response, state, onAdd, favoriteDishes, favoriteRestaurants, feedbackEntries, favoritePending, feedbackPending, onToggleDishFavorite, onToggleRestaurantFavorite, onFeedback }: { response: RecommendationResponse | null; state: "loading" | "ready" | "error"; onAdd: (dish: Dish) => void; favoriteDishes: FavoriteDish[]; favoriteRestaurants: FavoriteRestaurant[]; feedbackEntries: RecommendationFeedbackEntry[]; favoritePending: string[]; feedbackPending: string[]; onToggleDishFavorite: (item: { id: string; name: string; restaurant_id: string; restaurant_name: string; price: string | number; cuisine: string }) => void; onToggleRestaurantFavorite: (item: { id: string; name: string; city: string; cuisine: string; rating: string | number }) => void; onFeedback: (dishId: string, dishName: string, action: RecommendationFeedbackAction | null) => void }) {
  const reasonLabels: Record<string, string> = { ordered_before: "Ordered before", ordered_repeatedly: "Ordered more than once", favorite_dish: "Saved dish", favorite_restaurant: "Saved restaurant", liked_dish: "You liked this dish", similar_to_liked_dish: "Similar to dishes you liked", similar_to_ordered_dish: "Similar to dishes you ordered", cuisine_preference: "Cuisine match", meal_period_match: "Meal period match", budget_fit: "Fits your budget", delivery_eligible: "Eligible for delivery", within_delivery_radius: "Within delivery radius", historical_price_fit: "Price preference", popular_completed_orders: "Popular choice", eligible_catalog_match: "Eligible menu match" };
  return <section className="personal-recommendations" aria-labelledby="personal-recommendations-title" aria-busy={state === "loading"} data-testid="recommendations">
    <div className="recommendations-heading"><div><span className="eyebrow">A LITTLE MORE PERSONAL</span><h3 id="personal-recommendations-title">Recommended for you</h3></div>{state === "ready" && response && <span className="recommendation-source">{response.source === "personalized" ? "PERSONAL PICKS" : "POPULAR PICKS"}</span>}</div>
    {state === "loading" && <p className="recommendation-state" role="status">Finding eligible dishes…</p>}
    {state === "error" && <p className="recommendation-state" role="status">Recommendations are unavailable right now. You can still explore the live menu or search with Genie.</p>}
    {state === "ready" && response && response.recommendations.length === 0 && <p className="recommendation-state" role="status">No eligible recommendations are available right now. Try searching the live menu.</p>}
    {state === "ready" && response && response.recommendations.length > 0 && <div className="recommendation-grid">
      {response.recommendations.map((recommendation) => {
        const { dish, restaurant } = recommendation.result;
        return <article className="recommendation-card" data-testid="recommendation-card" key={dish.id}>
          <FoodImage name={dish.name} src={dish.image_verified ? dish.image_url : null} className="recommendation-image" alt={dish.image_verified && dish.image_url ? `${dish.name} verified catalog image` : `${dish.name} catalog illustration`} />
          <div className="recommendation-card-body">
            <div className="recommendation-card-title"><strong>{dish.name}</strong><b>{money(dish.price)}</b></div>
            <span className="recommendation-restaurant">{restaurant.name}</span>
            <p>{recommendation.explanation?.trim() || "Selected from eligible dishes."}</p>
            {!!recommendation.reason_codes?.length && <div className="recommendation-reasons" aria-label="Why this was suggested">{recommendation.reason_codes.slice(0, 3).map((code) => reasonLabels[code] ? <span key={code}>{reasonLabels[code]}</span> : null)}</div>}
            <div className="recommendation-actions">
              <button type="button" className="recommendation-action" disabled={favoritePending.includes(`dish:${dish.id}`)} aria-pressed={favoriteDishes.some((item) => item.dish_id === dish.id)} aria-label={`${favoriteDishes.some((item) => item.dish_id === dish.id) ? "Remove" : "Add"} ${dish.name} ${favoriteDishes.some((item) => item.dish_id === dish.id) ? "from" : "to"} favourites`} onClick={() => onToggleDishFavorite({ id: dish.id, name: dish.name, restaurant_id: restaurant.id, restaurant_name: restaurant.name, price: dish.price, cuisine: dish.cuisine })}>{favoritePending.includes(`dish:${dish.id}`) ? "Saving…" : favoriteDishes.some((item) => item.dish_id === dish.id) ? "♥ Saved" : "♡ Save dish"}</button>
              <button type="button" className="recommendation-action" disabled={favoritePending.includes(`restaurant:${restaurant.id}`)} aria-pressed={favoriteRestaurants.some((item) => item.restaurant_id === restaurant.id)} aria-label={`${favoriteRestaurants.some((item) => item.restaurant_id === restaurant.id) ? "Remove" : "Add"} ${restaurant.name} ${favoriteRestaurants.some((item) => item.restaurant_id === restaurant.id) ? "from" : "to"} favourites`} onClick={() => onToggleRestaurantFavorite({ id: restaurant.id, name: restaurant.name, city: restaurant.city, cuisine: restaurant.cuisine, rating: restaurant.rating })}>{favoritePending.includes(`restaurant:${restaurant.id}`) ? "Saving…" : favoriteRestaurants.some((item) => item.restaurant_id === restaurant.id) ? "♥ Restaurant saved" : "♡ Save restaurant"}</button>
            </div>
            <div className="recommendation-actions feedback-actions" aria-label={`Feedback for ${dish.name}`}>
              {(["like", "dislike", "dismiss"] as const).map((action) => <button type="button" key={action} className="recommendation-action" disabled={feedbackPending.includes(`feedback:${dish.id}`)} aria-pressed={feedbackEntries.some((entry) => entry.dish_id === dish.id && entry.action === action)} aria-label={`${action[0].toUpperCase()}${action.slice(1)} ${dish.name}`} onClick={() => onFeedback(dish.id, dish.name, action)}>{feedbackEntries.some((entry) => entry.dish_id === dish.id && entry.action === action) ? `${action[0].toUpperCase()}${action.slice(1)} ✓` : `${action[0].toUpperCase()}${action.slice(1)}`}</button>)}
              {feedbackEntries.some((entry) => entry.dish_id === dish.id) && <button type="button" className="recommendation-action" disabled={feedbackPending.includes(`feedback:${dish.id}`)} onClick={() => onFeedback(dish.id, dish.name, null)} aria-label={`Clear feedback for ${dish.name}`}>Clear</button>}
            </div>
            <button type="button" className="recommendation-add" onClick={() => onAdd(dish)} aria-label={`Add ${dish.name} to cart`}><Icon name="plus" size={15} /> Add to cart</button>
          </div>
        </article>;
      })}
    </div>}
    {!!(favoriteDishes.length || favoriteRestaurants.length) && <div className="saved-favorites" aria-label="Your saved favourites"><h4>Saved favourites</h4><div>{favoriteDishes.map((item) => <button key={`dish-${item.dish_id}`} type="button" disabled={favoritePending.includes(`dish:${item.dish_id}`)} onClick={() => onToggleDishFavorite({ id: item.dish_id, name: item.dish_name, restaurant_id: item.restaurant_id, restaurant_name: item.restaurant_name, price: item.price, cuisine: item.cuisine })} aria-label={`Remove ${item.dish_name} from favourites`}>♥ {item.dish_name} <span>Remove</span></button>)}{favoriteRestaurants.map((item) => <button key={`restaurant-${item.restaurant_id}`} type="button" disabled={favoritePending.includes(`restaurant:${item.restaurant_id}`)} onClick={() => onToggleRestaurantFavorite({ id: item.restaurant_id, name: item.restaurant_name, city: item.city, cuisine: item.cuisine, rating: item.rating })} aria-label={`Remove ${item.restaurant_name} from favourites`}>♥ {item.restaurant_name} <span>Remove</span></button>)}</div></div>}
    {!!feedbackEntries.length && <div className="saved-favorites saved-feedback" aria-label="Your recommendation feedback"><h4>Recent feedback</h4><div>{feedbackEntries.filter((entry) => entry.action === "dismiss").map((entry) => <span key={entry.dish_id}>{entry.dish_name} dismissed <button type="button" disabled={feedbackPending.includes(`feedback:${entry.dish_id}`)} onClick={() => onFeedback(entry.dish_id, entry.dish_name, null)} aria-label={`Clear dismissed feedback for ${entry.dish_name}`}>Undo</button></span>)}</div></div>}
  </section>;
}

function RestaurantCards({ restaurants, dishes, onAdd, onSelect, selectedRestaurant }: { restaurants: Restaurant[]; dishes: Dish[]; onAdd: (dish: Dish) => void; onSelect: (restaurant: Restaurant) => void; selectedRestaurant: string }) {
  const restaurant = restaurants.find((item) => item.id === selectedRestaurant) || restaurants[0];
  if (!restaurants.length) return <div className="catalog-empty">No open restaurants matched this profile yet. Try another city or update your preferences.</div>;
  const restaurantIds = new Set(dishes.map((dish) => dish.restaurant_id));
  const showAllMatches = restaurantIds.size > 1;
  const visibleDishes = showAllMatches ? dishes : dishes.filter((dish) => dish.restaurant_id === restaurant?.id);
  const restaurantById = new Map(restaurants.map((item) => [item.id, item]));
  return (
    <div className="discovery-block">
      <div className="restaurant-strip">
        {restaurants.map((item) => (
          <button type="button" className={item.id === restaurant?.id ? "restaurant-card selected" : "restaurant-card"} key={item.id} onClick={() => onSelect(item)}>
            <div className="restaurant-image"><FoodImage name={item.name} src={item.image_url} kind="restaurant" className="card-photo" alt={`${item.name} restaurant image`} /><span>{Number(item.rating).toFixed(1)} ★</span></div>
            <div className="restaurant-card-copy"><strong>{item.name}</strong><small>{item.cuisine} · {item.delivery_min_minutes}–{item.delivery_max_minutes} min</small></div>
          </button>
        ))}
      </div>
      {!!visibleDishes.length && (
        <div className="dish-strip">
          {visibleDishes.map((dish) => (
            <article className="dish-card" id={`dish-${dish.id}`} key={dish.id}>
              <div className="dish-image">
                <FoodImage name={dish.name} src={dish.image_url} className="card-photo" alt={`${dish.name} illustrative image`} />
                {dish.image_category === "category-placeholder" && <span className="image-provenance">Illustration</span>}
                {dish.image_url && !dish.image_verified && <span className="image-provenance">Category photo</span>}
                <span className={dish.spice_level === "hot" ? "heat-pill hot" : "heat-pill"}>{dish.spice_level === "hot" ? "🌶 Hot" : dish.spice_level}</span>
              </div>
              <div className="dish-copy">
                {showAllMatches && <small className="dish-restaurant-match">{restaurantById.get(dish.restaurant_id)?.name}</small>}
                <div><strong>{dish.name}</strong><small>{dish.dietary_classification === "vegetarian" ? "🥬 " : ""}{dish.description.slice(0, 70)}</small></div>
                <div className="dish-card-bottom"><b>{money(dish.price)}</b><button onClick={() => onAdd(dish)} aria-label={`Add ${dish.name}`}><Icon name="plus" size={16} /></button></div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
function DestinationFields({ latitude, longitude, setLatitude, setLongitude, locationStatus, locationAddress, setLocationAddress, onUseLocation, onSaveAddress }: { latitude: string; longitude: string; setLatitude: (value: string) => void; setLongitude: (value: string) => void; locationStatus: string; locationAddress: string; setLocationAddress: (value: string) => void; onUseLocation: () => void; onSaveAddress: () => void }) {
  const retry = /denied|unable|timed out|retry/i.test(locationStatus);
  return <div className="destination-box"><span className="eyebrow">DELIVERY LOCATION</span><button type="button" className="button button-outline location-button" onClick={onUseLocation}>{retry ? "Retry location detection" : "Detect my location"}</button><label>Delivery address<input value={locationAddress} onChange={(event) => setLocationAddress(event.target.value)} placeholder="Detected address or enter manually" /></label><button type="button" className="button button-quiet" onClick={onSaveAddress}>Save delivery location</button><div><label>Latitude<input inputMode="decimal" value={latitude} onChange={(event) => setLatitude(event.target.value)} placeholder="Required for ETA" /></label><label>Longitude<input inputMode="decimal" value={longitude} onChange={(event) => setLongitude(event.target.value)} placeholder="Required for ETA" /></label></div><small role="status">{locationStatus || "Your location is used for distance and delivery-time estimates."}</small></div>;
}

function CartPanel({ cart, addresses, preview, previewAddress, setPreviewAddress, busy, budgetApproved, setBudgetApproved, onQuantity, onPreview, onApprove, onDismissPreview, onClose }: { cart: Cart | null; addresses: Account["profile"]["addresses"]; preview: Preview | null; previewAddress: string; setPreviewAddress: (id: string) => void; busy: boolean; budgetApproved: boolean; setBudgetApproved: (value: boolean) => void; onQuantity: (id: string, quantity: number) => void; onPreview: () => void; onApprove: () => void; onDismissPreview: () => void; onClose: () => void }) {
  return <div className="cart-panel"><div className="cart-heading"><div><span className="eyebrow">YOUR ORDER</span><h2>Cart <span>{cart?.items.length || 0}</span></h2></div><button className="cart-close" onClick={onClose} aria-label="Close cart"><Icon name="close" /></button><span className="secure-label">ðŸ”’ SECURE CHECKOUT</span></div>{cart?.items.length ? <><div className="cart-lines">{cart.items.map((item) => <div className="cart-line" key={item.id}><FoodImage name={item.dish.name} src={item.dish.image_url} className="food-thumb" alt="" /><div className="cart-line-main"><strong>{item.dish.name}</strong><small>{item.dish.cuisine}</small><div className="quantity-control"><button onClick={() => onQuantity(item.id, item.quantity - 1)} aria-label={`Decrease ${item.dish.name}`}>âˆ’</button><span>{item.quantity}</span><button onClick={() => onQuantity(item.id, item.quantity + 1)} aria-label={`Increase ${item.dish.name}`}>+</button></div></div><b>{money(item.subtotal)}</b></div>)}</div><div className="cart-address-select"><label htmlFor="cart-address">Deliver to</label><select id="cart-address" value={previewAddress} onChange={(event) => setPreviewAddress(event.target.value)}><option value="">Choose saved address</option>{addresses.map((address) => <option value={address.id} key={address.id}>{address.label} Â· {address.city}</option>)}</select></div><div className="cart-breakdown"><div><span>Subtotal</span><span>{money(cart.subtotal)}</span></div><div><span>Delivery fee</span><span>{money(cart.delivery_fee)}</span></div><div className="cart-total"><strong>Total</strong><strong>{money(cart.total)}</strong></div></div>{preview ? <div className="preview-card"><button className="preview-close" onClick={onDismissPreview} aria-label="Dismiss preview"><Icon name="close" size={16} /></button><span className="eyebrow">ORDER PREVIEW Â· REAL BACKEND</span><h3>Review before placing</h3><p>Delivering to {preview.delivery_address.label} Â· ETA {preview.items[0]?.estimated_delivery.total_eta_minutes ?? "â€”"} min</p><div className="preview-lines">{preview.items.map((item) => <div key={item.cart_item_id}><span>{item.dish_name} Ã— {item.quantity}</span><b>{money(item.subtotal)}</b></div>)}</div><div className="cart-total preview-total"><strong>Total</strong><strong>{money(preview.total)}</strong></div>{preview.requires_budget_approval && <label className="approval-check"><input type="checkbox" checked={budgetApproved} onChange={(event) => setBudgetApproved(event.target.checked)} />I explicitly approve a total above â‚¹{Number(preview.budget_approval_threshold).toLocaleString("en-IN")}.</label>}<button className="button button-primary full-button" disabled={busy || (preview.requires_budget_approval && !budgetApproved)} onClick={onApprove}>{busy ? "Placing orderâ€¦" : "Yes, place this order"}<Icon name="arrow" size={17} /></button><small className="approval-note">This action places the exact preview shown above.</small></div> : <button className="button button-primary full-button preview-button" onClick={onPreview} disabled={busy}>{busy ? "Preparing previewâ€¦" : "Preview order"}<Icon name="arrow" size={17} /></button>}<p className="cart-reassure"><Icon name="leaf" size={15} /> Restrictions are rechecked before an order is placed.</p></> : <div className="empty-cart"><div className="empty-bag"><Icon name="bag" size={26} /></div><h3>Your cart is waiting</h3><p>Choose something from the real menu and itâ€™ll appear here.</p><div className="empty-cart-note"><Icon name="spark" size={16} /> Your total updates as you add dishes.</div></div>}</div>;
}

function OrderCard({ order }: { order: Order }) {
  return <article className="history-card"><div className="history-card-top"><div className="history-order-mark"><Icon name="bag" size={20} /></div><div className="history-meta"><strong>Order #{order.id.slice(0, 8).toUpperCase()}</strong><small>{new Date(order.created_at).toLocaleDateString([], { month: "long", day: "numeric", year: "numeric" })}</small></div><span className={`status-pill ${order.status}`}>{statusLabel(order.status)}</span></div><div className="history-items">{order.items.map((item, index) => <span key={`${item.dish_name}-${index}`}>{item.quantity} Ã— {item.dish_name}</span>)}</div><div className="history-card-bottom"><span>Total <strong>{money(order.total)}</strong></span><Link href={`/tracking/${order.id}`}>Track order <Icon name="arrow" size={15} /></Link></div></article>;
}

function TrackingSteps({ status }: { status: string }) {
  const steps = ["placed", "accepted", "preparing", "out_for_delivery", "delivered"];
  const current = steps.indexOf(status);
  return <div className="tracking-steps">{steps.map((step, index) => <div key={step} className={`tracking-step ${index < current ? "done" : ""} ${index === current ? "current" : ""}`}><span className="step-dot">{index < current ? "âœ“" : index + 1}</span><div><strong>{statusLabel(step)}</strong><small>{index === current ? "Current status" : index < current ? "Completed" : "Up next"}</small></div>{index < steps.length - 1 && <i className="step-connector" />}</div>)}</div>;
}

function statusLabel(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

