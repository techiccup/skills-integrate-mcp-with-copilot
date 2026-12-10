const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const activities = {
  Chess: {
    description: "Strategy games",
    category: "Games",
    schedule: "Fridays, 5:00 PM - 6:00 PM",
    max_participants: 8,
    participants: [],
  },
  Art: {
    description: "Painting",
    category: "Arts",
    schedule: "Mondays, 2:00 PM - 3:00 PM",
    max_participants: 8,
    participants: [],
  },
  Math: {
    description: "Problem solving",
    category: "Academics",
    schedule: "Tuesdays, 3:30 PM - 4:30 PM",
    max_participants: 8,
    participants: [],
  },
};

class Element {
  constructor(id = "") {
    this.id = id;
    this.value = id === "activity-sort" ? "name" : "";
    this.children = [];
    this.listeners = {};
    this.classList = { add() {}, remove() {}, toggle() {} };
  }

  addEventListener(type, handler) {
    this.listeners[type] = handler;
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  replaceChildren(...children) {
    this.children = children;
  }

  add(child) {
    this.children.push(child);
  }

  getAttribute(name) {
    return this.attributes?.[name] ?? null;
  }

  reset() {}
  close() {}
  showModal() {}
}

async function loadApp(role = null) {
  const elements = new Map();
  const getElementById = (id) => {
    if (!elements.has(id)) {
      elements.set(id, new Element(id));
    }
    return elements.get(id);
  };
  let onReady;
  const document = {
    addEventListener(_type, callback) {
      onReady = callback;
    },
    getElementById,
    createElement: (tag) => new Element(tag),
    querySelectorAll: () => [],
  };
  const fetch = async (url) => ({
    ok: true,
    json: async () => url === "/auth/me"
      ? { authenticated: Boolean(role), role }
      : activities,
  });
  const Option = function Option(text, value) {
    this.text = text;
    this.value = value;
  };

  vm.runInNewContext(
    fs.readFileSync(path.join(__dirname, "../src/static/app.js"), "utf8"),
    { document, fetch, Option, console, setTimeout }
  );
  onReady();
  await new Promise((resolve) => setImmediate(resolve));
  return getElementById;
}

function activityNames(activitiesList) {
  return activitiesList.children.map((card) =>
    card.innerHTML.match(/<h4>(.*?)<\/h4>/)[1]
  );
}

test("search and category controls filter the activity cards", async () => {
  const getElement = await loadApp();
  const search = getElement("activity-search");
  const category = getElement("category-filter");
  const list = getElement("activities-list");

  search.value = "problem";
  search.listeners.input();
  assert.deepEqual(activityNames(list), ["Math"]);

  search.value = "";
  category.value = "Arts";
  category.listeners.change();
  assert.deepEqual(activityNames(list), ["Art"]);
});

test("start-time sort orders cards from earliest to latest", async () => {
  const getElement = await loadApp();
  const sort = getElement("activity-sort");
  sort.value = "time";
  sort.listeners.change();

  assert.deepEqual(activityNames(getElement("activities-list")), [
    "Art",
    "Math",
    "Chess",
  ]);
});

test("only teachers see per-activity registration controls", async () => {
  const anonymousGetElement = await loadApp();
  const anonymousCards = anonymousGetElement("activities-list").children;
  assert.ok(anonymousCards.every((card) => !card.innerHTML.includes("Register student")));

  const teacherGetElement = await loadApp("teacher");
  const teacherCards = teacherGetElement("activities-list").children;
  assert.ok(teacherCards.every((card) => card.innerHTML.includes("Register student")));
});
