import { expect, test, type Page } from "@playwright/test";

const account = {
  id: "browser-user",
  email: "browser@example.test",
  is_active: true,
  profile: { diet: "nonveg", allergens: [], default_food_budget: "500", city: "Bengaluru", addresses: [] },
};
const restaurant = {
  id: "restaurant-1", name: "Catalog Kitchen", city: "Bengaluru", cuisine: "Indian", rating: "4.5",
  description: "Stored restaurant", delivery_min_minutes: 20, delivery_max_minutes: 40,
  delivery_fee: "0", is_open: true, can_accept_orders: true, image_verified: false,
};
const dish = {
  id: "dish-1", restaurant_id: restaurant.id, name: "Catalog Biryani", price: "275.00", cuisine: "Indian",
  dietary_classification: "non_vegetarian", spice_level: "medium", description: "Stored dish description",
  allergens: [], is_available: true, orderable: true, image_url: "https://catalog.example.test/biryani.jpg",
  image_verified: true,
};
const personalizedItem = {
  source: "personalized",
  explanation: "Matches a cuisine found in your completed order history.",
  score: 0.8,
  reason_codes: ["cuisine_preference", "budget_fit"],
  explanation_source: "personalized",
  result: { restaurant, dish },
};
const personalizedResponse = {
  recommendations: [personalizedItem], source: "personalized", applied_maximum_price: "500", personalization_available: true,
};
const popularResponse = {
  recommendations: [{ ...personalizedItem, source: "popular_suggestion", explanation: "Popular among dishes in completed orders." }],
  source: "popular_suggestion", applied_maximum_price: null, personalization_available: false,
};
const emptyResponse = { recommendations: [], source: "popular_suggestion", applied_maximum_price: null, personalization_available: false };

async function visitWithRecommendations(
  page: Page,
  response: unknown,
  options: { delay?: number; status?: number } = {},
) {
  await page.addInitScript(() => localStorage.setItem("twiggy_token", "browser-session-token"));
  await page.route("https://catalog.example.test/biryani.jpg", (route) => route.fulfill({ status: 200, contentType: "image/svg+xml", body: "<svg xmlns='http://www.w3.org/2000/svg' width='8' height='8'><rect width='8' height='8' fill='green'/></svg>" }));
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json; charset=utf-8", body: JSON.stringify(body) });
    if (path === "/api/users/me") return json(account);
    if (path === "/api/cart") return json({ id: "cart-1", version: 1, restaurant_id: null, items: [], subtotal: "0", delivery_fee: "0", total: "0" });
    if (path === "/api/cart/items") return json({ id: "cart-item-1" }, 201);
    if (path === "/api/orders") return json([]);
    if (path === "/api/favorites/me") return json({ dishes: [], restaurants: [] });
    if (path === "/api/recommendations/feedback/me") return json({ feedback: [] });
    if (path === "/api/llm/config") return json({ provider: "groq", mode: "auto" });
    if (path === "/api/llm/status") return json({ providers: [] });
    if (path === "/api/restaurants") return json([]);
    if (path === "/api/location/current") return json({ location: null });
    if (path === "/api/recommendations/me") {
      if (options.delay) await new Promise((resolve) => setTimeout(resolve, options.delay));
      return json(options.status && options.status >= 400 ? { detail: "controlled API error" } : response, options.status ?? 200);
    }
    return json({});
  });
  await page.goto("/");
  await expect(page.getByTestId("recommendations")).toBeVisible();
}

test("recommendations show a loading state and then an empty state", async ({ page }) => {
  await visitWithRecommendations(page, emptyResponse, { delay: 500 });
  await expect(page.getByRole("status").filter({ hasText: "Finding eligible dishes" })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "No eligible recommendations" })).toBeVisible();
});

test("personalized results show dish, price, restaurant, explanation and verified image", async ({ page }) => {
  await visitWithRecommendations(page, personalizedResponse);
  const card = page.getByTestId("recommendation-card");
  await expect(page.getByText("PERSONAL PICKS")).toBeVisible();
  await expect(card.getByText("Catalog Biryani")).toBeVisible();
  await expect(card.getByText("Catalog Kitchen")).toBeVisible();
  await expect(card.getByText(/Matches a cuisine/)).toBeVisible();
  await expect(card.getByText(/₹275/)).toBeVisible();
  await expect(card.getByAltText("Catalog Biryani verified catalog image")).toBeVisible();
});

test("popular fallback is labelled as popular suggestions", async ({ page }) => {
  await visitWithRecommendations(page, popularResponse);
  await expect(page.getByText("POPULAR PICKS")).toBeVisible();
  await expect(page.getByText(/Popular among dishes in completed orders/)).toBeVisible();
});

test("recommendation reasons are rendered as labels without showing ranking scores", async ({ page }) => {
  await visitWithRecommendations(page, personalizedResponse);
  await expect(page.getByText("Cuisine match")).toBeVisible();
  await expect(page.getByText("Fits your budget")).toBeVisible();
  await expect(page.getByText("0.8", { exact: true })).toHaveCount(0);
});

test("empty results are shown gracefully", async ({ page }) => {
  await visitWithRecommendations(page, emptyResponse);
  await expect(page.getByRole("status").filter({ hasText: "No eligible recommendations" })).toBeVisible();
});

test("recommendation API failures are shown gracefully", async ({ page }) => {
  await visitWithRecommendations(page, emptyResponse, { status: 503 });
  await expect(page.getByRole("status").filter({ hasText: "Recommendations are unavailable right now" })).toBeVisible();
});

test("adding a recommendation uses the authenticated cart endpoint", async ({ page }) => {
  let posted: unknown;
  let authorization = "";
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === "/api/cart/items" && request.method() === "POST") {
      posted = request.postDataJSON();
      authorization = request.headers().authorization ?? "";
    }
  });
  await visitWithRecommendations(page, personalizedResponse);
  await page.getByRole("button", { name: "Add Catalog Biryani to cart" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Catalog Biryani added to your cart" })).toBeVisible();
  await expect.poll(() => posted).toEqual({ dish_id: "dish-1", quantity: 1 });
  await expect.poll(() => authorization).toBe("Bearer browser-session-token");
});

test("dish and restaurant favourites toggle through authenticated APIs and restore on refresh", async ({ page }) => {
  const calls: string[] = [];
  await page.addInitScript(() => localStorage.setItem("twiggy_token", "browser-session-token"));
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json; charset=utf-8", body: JSON.stringify(body) });
    if (path === "/api/users/me") return json(account);
    if (path === "/api/cart") return json({ id: "cart-1", version: 1, restaurant_id: null, items: [], subtotal: "0", delivery_fee: "0", total: "0" });
    if (path === "/api/orders") return json([]);
    if (path === "/api/llm/config") return json({ provider: "groq", mode: "auto" });
    if (path === "/api/llm/status") return json({ providers: [] });
    if (path === "/api/restaurants") return json([]);
    if (path === "/api/location/current") return json({ location: null });
    if (path === "/api/recommendations/me") return json(personalizedResponse);
    if (path === "/api/favorites/me") return json({ dishes: calls.includes("DELETE dish") ? [] : calls.includes("PUT dish") ? [{ favorite_id: "fav-1", dish_id: dish.id, dish_name: dish.name, restaurant_id: restaurant.id, restaurant_name: restaurant.name, price: dish.price, cuisine: dish.cuisine, created_at: new Date().toISOString() }] : [], restaurants: calls.includes("PUT restaurant") ? [{ favorite_id: "fav-r", restaurant_id: restaurant.id, restaurant_name: restaurant.name, city: restaurant.city, cuisine: restaurant.cuisine, rating: restaurant.rating, created_at: new Date().toISOString() }] : [] });
    if (path === "/api/recommendations/feedback/me") return json({ feedback: [] });
    if (path === `/api/favorites/dishes/${dish.id}`) { calls.push(`${request.method()} dish`); return request.method() === "DELETE" ? route.fulfill({ status: 204 }) : json({ favorite_id: "fav-1", dish_id: dish.id, dish_name: dish.name, restaurant_id: restaurant.id, restaurant_name: restaurant.name, price: dish.price, cuisine: dish.cuisine, created_at: new Date().toISOString() }); }
    if (path === `/api/favorites/restaurants/${restaurant.id}`) { calls.push(`${request.method()} restaurant`); return request.method() === "DELETE" ? route.fulfill({ status: 204 }) : json({ favorite_id: "fav-r", restaurant_id: restaurant.id, restaurant_name: restaurant.name, city: restaurant.city, cuisine: restaurant.cuisine, rating: restaurant.rating, created_at: new Date().toISOString() }); }
    return json({});
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Add Catalog Biryani to favourites" }).click();
  await expect(page.getByTestId("recommendation-card").getByRole("button", { name: "Remove Catalog Biryani from favourites" })).toBeVisible();
  await page.getByTestId("recommendation-card").getByRole("button", { name: "Add Catalog Kitchen to favourites" }).click();
  await expect(page.getByTestId("recommendation-card").getByRole("button", { name: "Remove Catalog Kitchen from favourites" })).toBeVisible();
  await page.reload();
  await expect(page.getByTestId("recommendation-card").getByRole("button", { name: "Remove Catalog Biryani from favourites" })).toBeVisible();
  await expect(page.getByTestId("recommendation-card").getByRole("button", { name: "Remove Catalog Kitchen from favourites" })).toBeVisible();
  await expect.poll(() => calls).toEqual(["PUT dish", "PUT restaurant"]);
});

test("feedback can be changed, cleared and dismiss removes only after API confirmation", async ({ page }) => {
  const calls: string[] = [];
  let storedAction: string | null = null;
  await page.addInitScript(() => localStorage.setItem("twiggy_token", "browser-session-token"));
  await page.route("**/api/**", async (route) => {
    const request = route.request(); const path = new URL(request.url()).pathname;
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json; charset=utf-8", body: JSON.stringify(body) });
    if (path === "/api/users/me") return json(account);
    if (path === "/api/cart") return json({ id: "cart-1", version: 1, restaurant_id: null, items: [], subtotal: "0", delivery_fee: "0", total: "0" });
    if (path === "/api/orders") return json([]);
    if (path === "/api/llm/config") return json({ provider: "groq", mode: "auto" });
    if (path === "/api/llm/status") return json({ providers: [] });
    if (path === "/api/restaurants") return json([]);
    if (path === "/api/location/current") return json({ location: null });
    if (path === "/api/favorites/me") return json({ dishes: [], restaurants: [] });
    if (path === "/api/recommendations/feedback/me") return json({ feedback: storedAction ? [{ dish_id: dish.id, dish_name: dish.name, action: storedAction, updated_at: "2026-01-01T00:00:00Z" }] : [] });
    if (path === "/api/recommendations/me") return json(personalizedResponse);
    if (path === `/api/recommendations/feedback/${dish.id}`) {
      calls.push(request.method() === "DELETE" ? "DELETE" : request.postDataJSON().action);
      if (request.method() === "DELETE") { storedAction = null; return route.fulfill({ status: 204 }); }
      storedAction = request.postDataJSON().action;
      return json({ dish_id: dish.id, action: request.postDataJSON().action, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" });
    }
    return json({});
  });
  await page.goto("/");
  const card = page.getByTestId("recommendation-card");
  await card.getByRole("button", { name: "Like Catalog Biryani", exact: true }).click();
  await expect(card.getByRole("button", { name: "Like Catalog Biryani", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(page.getByTestId("recommendation-card").getByRole("button", { name: "Like Catalog Biryani", exact: true })).toHaveAttribute("aria-pressed", "true");
  const refreshedCard = page.getByTestId("recommendation-card");
  await refreshedCard.getByRole("button", { name: "Dislike Catalog Biryani", exact: true }).click();
  await expect(refreshedCard.getByRole("button", { name: "Dislike Catalog Biryani", exact: true })).toHaveAttribute("aria-pressed", "true");
  await refreshedCard.getByRole("button", { name: "Clear feedback for Catalog Biryani" }).click();
  await expect(refreshedCard.getByRole("button", { name: "Clear feedback for Catalog Biryani" })).toHaveCount(0);
  await refreshedCard.getByRole("button", { name: "Dismiss Catalog Biryani" }).click();
  await expect(page.getByTestId("recommendation-card")).toHaveCount(0);
  await expect.poll(() => calls).toEqual(["like", "dislike", "DELETE", "dismiss"]);
});

test("failed favourite update rolls back optimistic state and 401 redirects to sign in", async ({ page }) => {
  let rejectFavorite = true;
  await page.addInitScript(() => localStorage.setItem("twiggy_token", "browser-session-token"));
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json; charset=utf-8", body: JSON.stringify(body) });
    if (path === "/api/users/me") return json(account);
    if (path === "/api/cart") return json({ id: "cart-1", version: 1, restaurant_id: null, items: [], subtotal: "0", delivery_fee: "0", total: "0" });
    if (path === "/api/orders") return json([]);
    if (path === "/api/llm/config") return json({ provider: "groq", mode: "auto" });
    if (path === "/api/llm/status") return json({ providers: [] });
    if (path === "/api/restaurants") return json([]);
    if (path === "/api/location/current") return json({ location: null });
    if (path === "/api/favorites/me") return json({ dishes: [], restaurants: [] });
    if (path === "/api/recommendations/feedback/me") return json({ feedback: [] });
    if (path === "/api/recommendations/me") return json(personalizedResponse);
    if (path === `/api/favorites/dishes/${dish.id}`) return rejectFavorite ? json({ detail: "controlled failure" }, 500) : json({});
    return json({});
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Add Catalog Biryani to favourites" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "controlled failure" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add Catalog Biryani to favourites" })).toBeVisible();
  rejectFavorite = false;
  await page.route("**/api/recommendations/feedback/me", (route) => route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ detail: "expired" }) }));
  await page.reload();
  await expect(page).toHaveURL(/\/login$/);
});
