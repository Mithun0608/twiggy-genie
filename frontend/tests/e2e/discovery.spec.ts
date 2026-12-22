import { test, expect } from "@playwright/test";

const account = (diet: string) => ({ id:"u1",email:"browser@example.com",is_active:true,profile:{diet,allergens: diet === "veg" ? ["peanuts"] : [],default_food_budget:"500",city:"Bengaluru",addresses:[]} });
const dish = (name: string) => ({ id:name,restaurant_id:"r1",source_type:"synthetic",source_dataset:"browser-test",source_id:name,name,portion_size:"regular",price:"250.00",cuisine:"Indian",image_url:null,image_source:null,image_category:null,image_license:null,image_verified:false,image_dataset_id:null,dietary_classification:"non_vegetarian",jain_friendly:false,egg_classification:"contains_egg",spice_level:"medium",allergens:[],preparation_time_minutes:20,description:name,is_available:true,allergen_information_complete:true,estimated_delivery:null,orderable:true });
const restaurant = { id:"r1",source_type:"synthetic",source_dataset:"browser-test",source_id:"R1",name:"Test Kitchen",city:"Bengaluru",address:"Test",cuisine:"Indian",image_url:null,image_source:null,image_category:null,image_license:null,image_verified:false,image_dataset_id:null,rating:"4.5",opening_time:"09:00:00",closing_time:"22:00:00",is_open:true,description:"Test",latitude:"12.9",longitude:"77.5",delivery_min_minutes:20,delivery_max_minutes:40,delivery_fee:"0",minimum_order:"0",delivery_radius_km:"10",delivery_available:true,can_accept_orders:true };

const emptyRecommendations = { recommendations: [], source: "popular_suggestion", applied_maximum_price: null, personalization_available: false };

async function setup(page, diet: string, searchBody: unknown, recommendations = emptyRecommendations, options: { delay?: number; recommendationStatus?: number } = {}) {
  await page.addInitScript(() => localStorage.setItem("twiggy_token", "browser-test-token"));
  await page.route("**/api/**", async route => {
    const url = new URL(route.request().url());
    let body: unknown = {};
    if (url.pathname === "/api/users/me") body = account(diet);
    else if (url.pathname === "/api/cart") body = {id:"c1",version:1,restaurant_id:null,items:[],subtotal:"0",delivery_fee:"0",total:"0"};
    else if (url.pathname === "/api/cart/items") body = {id:"ci1"};
    else if (url.pathname === "/api/orders") body = [];
    else if (url.pathname === "/api/favorites/me") body = { dishes: [], restaurants: [] };
    else if (url.pathname === "/api/recommendations/feedback/me") body = { feedback: [] };
    else if (url.pathname === "/api/llm/config") body = {provider:"groq",mode:"auto"};
    else if (url.pathname === "/api/llm/status") body = {providers:[]};
    else if (url.pathname === "/api/restaurants") body = [];
    else if (url.pathname === "/api/dishes") body = [];
    else if (url.pathname === "/api/dishes/search") body = searchBody;
    else if (url.pathname === "/api/recommendations/me") {
      if (options.delay) await new Promise(resolve => setTimeout(resolve, options.delay));
      body = recommendations;
      return route.fulfill({status:options.recommendationStatus ?? 200,contentType:"application/json; charset=utf-8",body:JSON.stringify(body)});
    }
    else return route.fulfill({status:200,contentType:"application/json",body:"{}"});
    return route.fulfill({status:200,contentType:"application/json; charset=utf-8",body:JSON.stringify(body)});
  });
  await page.goto("/");
  await expect(page.getByPlaceholder(/Tell Genie/)).toBeVisible();
}

test("vegetarian conflict explanation renders without generic empty message", async ({page}) => {
  await setup(page,"veg",{query:"chicken biryani",maximum_price:"300",needs_location:false,conflict:"dietary_preference",explanation:"The requested chicken biryani conflicts with your vegetarian preference. I can help find a vegetarian alternative instead.",results:[]});
  await page.getByPlaceholder(/Tell Genie/).fill("Give me chicken biryani under ₹300."); await page.getByRole("button",{name:"Send message"}).click();
  await expect(page.getByText(/conflicts with your vegetarian preference/)).toBeVisible();
  await expect(page.getByText(/couldn't find an available menu item/)).toHaveCount(0);
});

test("general chicken search renders both result cards", async ({page}) => {
  await setup(page,"nonveg",{query:"chicken biryani",maximum_price:"300",needs_location:false,conflict:null,results:["Chicken Biryani A","Chicken Biryani B"].map(name=>({restaurant,dish:dish(name)}))});
  await page.getByPlaceholder(/Tell Genie/).fill("Give me chicken biryani under ₹300."); await page.getByRole("button",{name:"Send message"}).click();
  await expect(page.locator(".dish-card").filter({hasText:"Chicken Biryani A"}).first()).toBeVisible(); await expect(page.locator(".dish-card").filter({hasText:"Chicken Biryani B"}).first()).toBeVisible();
  await expect(page.getByText(/conflicts with your vegetarian preference/)).toHaveCount(0);
});

test("ordinary empty search shows normal no-results message", async ({page}) => {
  await setup(page,"nonveg",{query:"unavailable dish",maximum_price:null,needs_location:false,results:[]});
  await page.getByPlaceholder(/Tell Genie/).fill("Find unavailable dish"); await page.getByRole("button",{name:"Send message"}).click();
  await expect(page.getByText(/couldn't find an available menu item/)).toBeVisible();
});

test("rupee query is encoded and price is displayed", async ({page}) => {
  await setup(page,"nonveg",{query:"dish",maximum_price:"300",needs_location:false,results:[{restaurant,dish:{...dish("Chicken Biryani"),price:"299.00"}}]});
  let observed=""; page.on("request",r=>{if(new URL(r.url()).pathname==="/api/dishes/search") observed=new URL(r.url()).searchParams.get("query")||"";});
  await page.getByPlaceholder(/Tell Genie/).fill("Give me chicken biryani under ₹300."); await page.getByRole("button",{name:"Send message"}).click();
  await expect.poll(()=>observed).toContain("₹300"); await expect(page.getByText(/₹299/).first()).toBeVisible();
});
