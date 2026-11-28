
let telegramApp = null;
let userId = null;
let selectedCase = null;


// Запуск приложения

document.addEventListener("DOMContentLoaded", async () => {
    telegramApp = window.Telegram?.WebApp;

    if (!telegramApp) {
        showError("Открой TF2Rewards через Telegram.");
        return;
    }

    telegramApp.ready();
    telegramApp.expand();

    await login();

    document.getElementById("daily-button").addEventListener(
        "click",
        claimDailyBonus
    );

    document.getElementById("back-to-cases").onclick = () => {
        document.querySelector(".cases.section").style.display = "";
        document.getElementById("case-page").style.display = "none";
    };

    document.getElementById("open-selected-case").onclick = () => {
        if (selectedCase) {
            openCase(selectedCase.id);
        }
    };
});


// Общая функция запросов к серверу

async function apiRequest(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        headers: {
            ...(options.headers || {}),
            "X-Telegram-Init-Data": telegramApp.initData
        }
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(
            data.detail || "Ошибка обращения к серверу"
        );
    }

    return data;
}


// Сообщение об ошибке

function showError(message) {
    const container = document.getElementById("cases-container");

    if (container) {
        container.textContent = message;
    }

    console.error(message);
}


// Вход через Telegram

async function login() {
    try {
        if (!telegramApp.initData) {
            throw new Error(
                "Telegram не передал данные авторизации. Открой приложение через бота."
            );
        }

        const user = await apiRequest("/api/me");

        userId = user.id;

        document.getElementById("username").textContent =
            user.username;

        await loadProfile();
        await loadCases();
        await loadInventory();
        await loadHistory();

    } catch (error) {
        console.error(error);
        showError(error.message);
    }
}


// Загрузка профиля

async function loadProfile() {
    const user = await apiRequest("/api/me");

    document.getElementById("username").textContent =
        user.username;

    document.getElementById("coins").textContent =
        user.coins;

    document.getElementById("level").textContent =
        user.level;

    document.getElementById("xp").textContent =
        user.xp;

    document.getElementById("inventory-count").textContent =
        user.inventory_count;
}


// Загрузка кейсов

async function loadCases() {
    const cases = await apiRequest("/api/cases");

    const container = document.getElementById("cases-container");

    container.innerHTML = "";

    const caseImages = {
        "МГЕ братки": "mge_case.png.webp",
        "Главный машинист": "Инженер.jpg",
        "Паровозик": "Паровозик.jpg",
        "Не роняй мыло": "Скаут.jpg",
        "Не заходи на сервер в 3:00": "Снайпер.jpg",
        "Последний вагончик": "Билет на паровозик.jpg",
        "Тик-так": "Пыхтящий паровоз.jpg",
        "Братский подгон": "В деревне рвут.jpg",
        "Машинист": "Сырный паровозик.jpg",
        "Поезд в никуда": "Этот прицел просто имба.jpg"
    };

    cases.forEach(item => {
        const card = document.createElement("div");
        card.className = "case-card";

        const icon = document.createElement("img");
        icon.className = "case-icon";

        const imageName = caseImages[item.name];

        if (imageName) {
            icon.src = "/static/images/" + encodeURIComponent(imageName);
        }

        icon.alt = item.name;

        const title = document.createElement("h3");
        title.textContent = item.name;

        const description = document.createElement("p");
        description.textContent = item.description;

        const price = document.createElement("div");
        price.className = "case-price";
        price.textContent = `🪙 ${item.price} монет`;

        const button = document.createElement("button");
        button.textContent = "Посмотреть кейс";

        card.addEventListener("click", () => {
            openCasePage(item);
        });

        button.addEventListener("click", event => {
            event.stopPropagation();
            openCasePage(item);
        });

        card.append(
            icon,
            title,
            description,
            price,
            button
        );

        container.appendChild(card);
    });
}


// Открытие страницы кейса

async function openCasePage(item) {
    selectedCase = item;

    document.querySelector(".cases.section").style.display = "none";

    const page = document.getElementById("case-page");
    page.style.display = "block";

    document.getElementById("selected-case-name").textContent =
        item.name;

    document.getElementById("selected-case-description").textContent =
        item.description;

    document.getElementById("open-selected-case").textContent =
        `Открыть за ${item.price} монет`;

    await loadCaseItems(item.id);
}


// Загрузка предметов кейса

async function loadCaseItems(caseId) {
    const container = document.getElementById("case-items-container");

    container.innerHTML = "<p>Загрузка предметов...</p>";

    try {
        const items = await apiRequest(
            `/api/cases/${caseId}/items`
        );

        container.innerHTML = "";

        items.forEach(item => {
            const card = document.createElement("div");
            card.className = "case-item-card";

            const qualityClass = (item.quality || "обычный")
                .toLowerCase()
                .replace(/[^a-zа-яё0-9]/gi, "-");

            card.classList.add("quality-" + qualityClass);

            if (item.image_url) {
                const image = document.createElement("img");
                image.src = item.image_url;
                image.alt = item.item_name;
                card.appendChild(image);
            }

            const name = document.createElement("h4");
            name.textContent = item.item_name;

            const quality = document.createElement("p");
            quality.textContent = item.quality || "Обычный";

            const price = document.createElement("p");
            price.textContent = `🪙 ${item.price} монет`;

            card.append(name, quality, price);
            container.appendChild(card);
        });

        if (items.length === 0) {
            container.textContent = "В этом кейсе пока нет предметов.";
        }

    } catch (error) {
        console.error(error);
        container.textContent = error.message;
    }
}


// Открытие кейса с анимацией

async function openCase(caseId) {
    const button = document.getElementById("open-selected-case");
    const roulette = document.getElementById("case-roulette");

    if (!userId || !selectedCase) {
        return;
    }

    button.disabled = true;
    button.textContent = "Открываем кейс...";

    try {
        const items = await apiRequest(
            `/api/cases/${caseId}/items`
        );

        if (items.length === 0) {
            throw new Error("В кейсе нет предметов");
        }

        // Сервер сам определяет игрока по Telegram
        const data = await apiRequest(
            `/api/cases/${caseId}/open`,
            { method: "POST" }
        );

        function showItem(item) {
            roulette.innerHTML = "";

            if (item.image_url) {
                const image = document.createElement("img");

                image.src = item.image_url;
                image.alt = item.item_name;
                image.style.width = "100px";
                image.style.height = "100px";
                image.style.objectFit = "contain";

                roulette.appendChild(image);
            }

            const name = document.createElement("h4");
            name.textContent = item.item_name;

            const quality = document.createElement("p");
            quality.textContent = item.quality || "Обычный";

            roulette.append(name, quality);
        }

        let counter = 0;
        const totalSteps = 25;

        await new Promise(resolve => {
            function spin() {
                const randomItem =
                    items[Math.floor(Math.random() * items.length)];

                showItem(randomItem);

                counter++;

                if (counter < totalSteps) {
                    const delay = 50 + counter * 12;
                    setTimeout(spin, delay);
                } else {
                    showItem(data.item);

                    roulette.style.borderColor = "#e5a52b";
                    roulette.style.boxShadow = "0 0 20px #e5a52b";

                    resolve();
                }
            }

            spin();
        });

        alert(
            `Поздравляем! Выпал предмет: ${data.item.item_name}`
        );

        await loadProfile();
        await loadInventory();
        await loadHistory();

    } catch (error) {
        console.error(error);
        alert(error.message || "Ошибка открытия кейса");

    } finally {
        button.disabled = false;

        if (selectedCase) {
            button.textContent =
                `Открыть за ${selectedCase.price} монет`;
        }
    }
}


// Ежедневный бонус

async function claimDailyBonus() {
    const message = document.getElementById("daily-message");
    const button = document.getElementById("daily-button");

    button.disabled = true;

    try {
        const data = await apiRequest(
            "/api/daily",
            { method: "POST" }
        );

        message.textContent =
            `Ты получил ${data.reward} монет! Серия: ${data.streak} дней.`;

        await loadProfile();
        await loadHistory();

    } catch (error) {
        message.textContent = error.message;

    } finally {
        button.disabled = false;
    }
}


// Загрузка инвентаря

async function loadInventory() {
    const items = await apiRequest("/api/inventory");

    const container =
        document.getElementById("inventory-container");

    container.innerHTML = "";

    if (items.length === 0) {
        container.textContent = "Инвентарь пока пуст.";
        return;
    }

    items.forEach(item => {
        const card = document.createElement("div");
        card.className = "inventory-card";

        const title = document.createElement("h3");
        title.textContent = item.item_name;

        const quality = document.createElement("p");
        quality.textContent =
            `Качество: ${item.quality || "Не указано"}`;

        const price = document.createElement("p");
        price.textContent =
            `Рыночная стоимость: ${item.market_price_coins ?? "Нет данных"} монет`;

        const button = document.createElement("button");

        if (item.price_available && item.sell_price_coins > 0) {
            button.textContent =
                `Продать за ${item.sell_price_coins} монет`;

            button.addEventListener("click", () => {
                sellItem(item.id);
            });
        } else {
            button.textContent = "Продажа недоступна";
            button.disabled = true;
        }

        card.append(title, quality, price, button);
        container.appendChild(card);
    });
}


// Продажа предмета

async function sellItem(itemId) {
    if (!confirm("Ты действительно хочешь продать предмет?")) {
        return;
    }

    try {
        const data = await apiRequest(
            `/api/inventory/${itemId}/sell`,
            { method: "POST" }
        );

        alert(`Ты получил ${data.earned_coins} монет!`);

        await loadProfile();
        await loadInventory();
        await loadHistory();

    } catch (error) {
        console.error(error);
        alert(error.message || "Ошибка продажи предмета");
    }
}


// История операций

async function loadHistory() {
    const transactions = await apiRequest("/api/transactions");

    const container =
        document.getElementById("history-container");

    container.innerHTML = "";

    if (transactions.length === 0) {
        container.textContent = "История операций пока пуста.";
        return;
    }

    transactions.forEach(item => {
        const row = document.createElement("div");
        row.className = "history-item";

        const description = document.createElement("p");
        description.textContent = item.description;

        const operation = document.createElement("p");
        operation.textContent =
            `Операция: ${item.operation}`;

        const amount = document.createElement("p");
        amount.textContent =
            `Изменение баланса: ${item.amount} монет`;

        const date = document.createElement("p");
        date.textContent = item.created_at;

        row.append(
            description,
            operation,
            amount,
            date
        );

        container.appendChild(row);
    });
}
