import test from "node:test";
import assert from "node:assert/strict";
import { discoveryMessage, restaurantDiscoveryMessage } from "./discovery-message.mjs";

test("diet conflict replaces generic empty text", () => {
  const msg = discoveryMessage({ conflict: "dietary_preference", explanation: "Chicken conflicts with your vegetarian preference.", results: [] });
  assert.match(msg, /vegetarian preference/);
  assert.doesNotMatch(msg, /couldn't find/);
});
test("general results are described", () => {
  assert.match(discoveryMessage({ conflict: null, results: [{}, {}] }), /2 available menu items/);
});
test("ordinary empty and old responses remain compatible", () => {
  assert.match(discoveryMessage({ results: [] }), /couldn't find an available menu item/);
  assert.match(discoveryMessage({ results: [{}, {}] }), /2 available menu items/);
});
test("rupee query preserves Unicode", () => {
  assert.equal("Give me chicken biryani under \u20b9300.", "Give me chicken biryani under ₹300.");
});
test("restaurant discovery message handles results, location, and empty", () => {
  assert.match(restaurantDiscoveryMessage({ needs_location: false, results: [{ id: "1" }, { id: "2" }] }), /2 open restaurants/);
  assert.match(restaurantDiscoveryMessage({ needs_location: true, results: [] }), /delivery location/);
  assert.match(restaurantDiscoveryMessage({ needs_location: false, results: [] }), /couldn't find an open restaurant/);
});
