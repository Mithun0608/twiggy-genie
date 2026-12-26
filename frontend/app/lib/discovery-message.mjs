export function discoveryMessage(discovery) {
  if (Boolean(discovery.conflict) && discovery.explanation) return discovery.explanation;
  if (discovery.needs_location) return "I need your delivery location to filter by delivery time. Detect or save your location, then ask again.";
  if (discovery.results?.length) {
    return `I found ${discovery.results.length} available menu item${discovery.results.length === 1 ? "" : "s"} matching your request. The listed dish prices and restaurant details come from the linked menu records. Select a dish below to add it to your cart.`;
  }
  return "I couldn't find an available menu item matching all of those filters in your city. Try another dish or relax one of the conditions.";
}

export function restaurantDiscoveryMessage(discovery) {
  if (discovery.needs_location) {
    return discovery.explanation || "I need your delivery location to filter restaurants by delivery time. Detect or save your location, then ask again.";
  }
  if (discovery.results?.length) {
    return `I found ${discovery.results.length} open restaurant${discovery.results.length === 1 ? "" : "s"} matching your request. Select a restaurant below to browse its available menu.`;
  }
  return "I couldn't find an open restaurant matching all of those filters in your city. Try relaxing one of the conditions.";
}
