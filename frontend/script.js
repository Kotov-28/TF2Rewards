
// Глобальные переменные

let telegramApp = null;
let userId = null;
let selectedCase = null;
let adminSelectedPlayer = null;

let upgradeInventory = [];
let upgradeTargets = [];
let selectedUpgradeItem = null;
let selectedUpgradeTarget = null;

let upgradeSpinning = false;

// Запуск приложения

document.addEventListener("DOMContentLoaded", async () => {
    telegramApp = window.Telegram?.WebApp;

    if (!telegramApp) {
        showError("Открой TF2Rewards через Telegram.");
        return;
    }

    telegramApp.ready();
    telegramApp.expand();

    setupNavigation();

    await login();

    setupAdminPanel();
    setupUpgrade();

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

// Нижняя навигация

function setupNavigation() {
    const navButtons = document.querySelectorAll(".nav-button");
    const navParts = document.querySelectorAll(".nav-part");

    navButtons.forEach(button => {
        button.addEventListener("click", () => {
            const page = button.dataset.page;

            navButtons.forEach(item => {
                item.classList.remove("active");
            });

            button.classList.add("active");

            navParts.forEach(section => {
                section.classList.toggle(
                    "nav-active",
                    section.dataset.navPage === page
                );
            });

            window.scrollTo({
                top: 0,
                behavior: "smooth"
            });
        });
    });
}

// Настройка админ-панели

function setupAdminPanel() {
    const searchButton = document.getElementById("admin-search-button");

    if (!searchButton) return;

    searchButton.addEventListener("click", searchAdminPlayers);

    document.getElementById("admin-search-input")
        .addEventListener("keydown", event => {
            if (event.key === "Enter") {
                searchAdminPlayers();
            }
        });

    document.getElementById("admin-add-coins").onclick =
        () => manageAdminCoins("add");

    document.getElementById("admin-remove-coins").onclick =
        () => manageAdminCoins("remove");

    document.getElementById("admin-set-coins").onclick =
        () => manageAdminCoins("set");

    document.getElementById("admin-ban-button").onclick =
        () => manageAdminBan(true);

    document.getElementById("admin-unban-button").onclick =
        () => manageAdminBan(false);
}

// Поиск игроков

async function searchAdminPlayers() {
    const query = document.getElementById("admin-search-input").value.trim();
    const container = document.getElementById("admin-players-container");

    if (!query) {
        container.textContent = "Введите Telegram ID или username.";
        return;
    }

    container.textContent = "Поиск...";

    try {
        const data = await apiRequest(
            "/api/admin/players?q=" + encodeURIComponent(query)
        );

        container.innerHTML = "";

        if (!data.players || data.players.length === 0) {
            container.textContent = "Игроки не найдены.";
            return;
        }

        data.players.forEach(player => {
            const button = document.createElement("button");

            button.type = "button";
            button.textContent =
                `${player.username || "Игрок"} | ID: ${player.id} | ${player.coins} монет`;

            button.addEventListener("click", () => {
                selectAdminPlayer(player);
            });

            container.appendChild(button);
        });

    } catch (error) {
        container.textContent = error.message;
    }
}

// Выбор игрока

function selectAdminPlayer(player) {
    adminSelectedPlayer = player;

    document.getElementById("admin-player-details").style.display = "block";

    document.getElementById("admin-player-name").textContent =
        player.username || "Игрок";

    document.getElementById("admin-player-id").textContent = player.id;
    document.getElementById("admin-player-coins").textContent = player.coins;

    document.getElementById("admin-player-status").textContent =
        player.is_banned ? "Заблокирован" : "Активен";

    document.getElementById("admin-message").textContent = "";
}

// Управление монетами

async function manageAdminCoins(action) {
    if (!adminSelectedPlayer) {
        alert("Сначала выберите игрока.");
        return;
    }

    const amount = Number(
        document.getElementById("admin-coins-amount").value
    );

    if (!Number.isSafeInteger(amount) || amount < 0) {
        alert("Введите корректное количество монет.");
        return;
    }

    if (action !== "set" && amount === 0) {
        alert("Количество монет должно быть больше нуля.");
        return;
    }

    try {
        const data = await apiRequest("/api/admin/coins", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                user_id: adminSelectedPlayer.id,
                amount: amount,
                action: action
            })
        });

        adminSelectedPlayer.coins = data.new_balance;

        document.getElementById("admin-player-coins").textContent =
            data.new_balance;

        document.getElementById("admin-message").textContent =
            `Баланс изменён: ${data.old_balance} → ${data.new_balance}`;

        await searchAdminPlayers();

    } catch (error) {
        document.getElementById("admin-message").textContent =
            error.message;
    }
}

// Блокировка и разблокировка

async function manageAdminBan(banned) {
    if (!adminSelectedPlayer) {
        alert("Сначала выберите игрока.");
        return;
    }

    const reason = document.getElementById("admin-ban-reason").value.trim();

    if (!confirm(
        banned
            ? "Заблокировать этого игрока?"
            : "Разблокировать этого игрока?"
    )) {
        return;
    }

    try {
        const data = await apiRequest("/api/admin/ban", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                user_id: adminSelectedPlayer.id,
                banned: banned,
                reason: reason
            })
        });

        adminSelectedPlayer.is_banned = banned;

        document.getElementById("admin-player-status").textContent =
            banned ? "Заблокирован" : "Активен";

        document.getElementById("admin-message").textContent =
            data.message;

    } catch (error) {
        document.getElementById("admin-message").textContent =
            error.message;
    }
}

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

        const adminPanel = document.getElementById("admin-panel");

        if (adminPanel) {
            adminPanel.style.display = user.is_admin ? "block" : "none";
        }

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

    document.getElementById("username").textContent = user.username;
    document.getElementById("coins").textContent = user.coins;
    document.getElementById("level").textContent = user.level;
    document.getElementById("xp").textContent = user.xp;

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

        card.append(icon, title, description, price, button);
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
        const items = await apiRequest(`/api/cases/${caseId}/items`);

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

// Открытие кейса с горизонтальной рулеткой

async function openCase(caseId) {
    const button = document.getElementById("open-selected-case");
    const roulette = document.getElementById("case-roulette");

    if (!userId || !selectedCase) return;

    button.disabled = true;
    button.textContent = "Открываем кейс...";

    roulette.style.borderColor = "";
    roulette.style.boxShadow = "";

    try {
        const items = await apiRequest(`/api/cases/${caseId}/items`);

        if (!items || items.length === 0) {
            throw new Error("В кейсе нет предметов");
        }

        const data = await apiRequest(
            `/api/cases/${caseId}/open`,
            { method: "POST" }
        );

        if (!data.item) {
            throw new Error("Сервер не вернул выигранный предмет");
        }

        const winningItem = data.item;

        roulette.innerHTML = "";

        const track = document.createElement("div");
        track.className = "roulette-track";
        roulette.appendChild(track);

        function createCard(item, isWinner = false) {
            const card = document.createElement("div");
            card.className = "roulette-card";

            if (isWinner) {
                card.classList.add("roulette-winner");
            }

            const qualityClass = (item.quality || "обычный")
                .toLowerCase()
                .replace(/[^a-zа-яё0-9]/gi, "-");

            card.classList.add("quality-" + qualityClass);

            const image = document.createElement("img");

            if (item.image_url) {
                image.src = item.image_url;
            } else {
                image.style.display = "none";
            }

            image.alt = item.item_name;
            image.onerror = () => image.style.display = "none";

            const name = document.createElement("h4");
            name.textContent = item.item_name;

            const quality = document.createElement("p");
            quality.textContent = item.quality || "Обычный";

            card.append(image, name, quality);

            return card;
        }

        for (let i = 0; i < 35; i++) {
            const randomItem =
                items[Math.floor(Math.random() * items.length)];

            track.appendChild(createCard(randomItem));
        }

        const winnerCard = createCard(winningItem, true);
        track.appendChild(winnerCard);

        for (let i = 0; i < 8; i++) {
            const randomItem =
                items[Math.floor(Math.random() * items.length)];

            track.appendChild(createCard(randomItem));
        }

        const rouletteWidth = roulette.clientWidth;

        const targetPosition =
            winnerCard.offsetLeft +
            winnerCard.offsetWidth / 2 -
            rouletteWidth / 2;

        track.style.transition = "none";
        track.style.transform = "translateX(0)";

        await new Promise(resolve => requestAnimationFrame(resolve));

        await new Promise(resolve => {
            track.style.transition =
                "transform 7s cubic-bezier(0.12, 0.75, 0.18, 1)";

            track.style.transform =
                `translateX(-${targetPosition}px)`;

            setTimeout(resolve, 7200);
        });

        roulette.style.borderColor = "#e5a52b";
        roulette.style.boxShadow = "0 0 25px #e5a52b";

        alert(`Поздравляем! Выпал предмет: ${winningItem.item_name}`);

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

    const container = document.getElementById("inventory-container");

    container.innerHTML = "";

    if (!items || items.length === 0) {
        container.textContent = "Инвентарь пока пуст.";
        return;
    }

    items.forEach(item => {
        const card = document.createElement("div");
        card.className = "inventory-card";

        const image = document.createElement("img");
        image.className = "inventory-item-image";
        image.src = item.image_url || "";
        image.alt = item.item_name;

        image.onerror = () => {
            image.style.display = "none";
        };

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

        card.append(image, title, quality, price, button);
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

    const container = document.getElementById("history-container");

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
        operation.textContent = `Операция: ${item.operation}`;

        const amount = document.createElement("p");
        amount.textContent =
            `Изменение баланса: ${item.amount} монет`;

        const date = document.createElement("p");
        date.textContent = item.created_at;

        row.append(description, operation, amount, date);
        container.appendChild(row);
    });
}

// ===============================
// АПГРЕЙД ПРЕДМЕТОВ
// ===============================

function setupUpgrade() {
    const openButton = document.getElementById("upgrade-open-button");
    const backButton = document.getElementById("upgrade-back-button");
    const startButton = document.getElementById("upgrade-start-button");

    if (!openButton || !backButton || !startButton) {
        console.error("Не найдены элементы апгрейда");
        return;
    }

    openButton.addEventListener("click", openUpgradePanel);
    backButton.addEventListener("click", closeUpgradePanel);
    startButton.addEventListener("click", startUpgrade);

    resetUpgradeWheel();
}

async function openUpgradePanel() {
    document.getElementById("games-menu").style.display = "none";
    document.getElementById("upgrade-panel").style.display = "block";

    await loadUpgradeItems();
}

function closeUpgradePanel() {
    document.getElementById("upgrade-panel").style.display = "none";
    document.getElementById("games-menu").style.display = "grid";
}

// Сброс колеса

function resetUpgradeWheel() {
    const wheel = document.getElementById("upgrade-wheel");

    if (!wheel) return;

    wheel.style.transition = "none";
    wheel.style.transform = "rotate(0deg)";
    wheel.style.setProperty("--chance", "0deg");
}

// Загрузка предметов для апгрейда

async function loadUpgradeItems() {
    try {
        const data = await apiRequest("/api/upgrade/items");

        upgradeInventory = data.inventory || [];
        upgradeTargets = data.targets || [];

        selectedUpgradeItem = null;
        selectedUpgradeTarget = null;

        renderUpgradeInventory();
        renderUpgradeTargets();
        updateUpgradePreview();

    } catch (error) {
        document.getElementById("upgrade-message").textContent =
            error.message;
    }
}

// Отображение предметов игрока

function renderUpgradeInventory() {
    const container = document.getElementById("upgrade-inventory");
    container.innerHTML = "";

    if (upgradeInventory.length === 0) {
        container.textContent = "У тебя пока нет предметов.";
        return;
    }

    upgradeInventory.forEach(item => {
        const card = document.createElement("button");
        card.type = "button";
        card.className = "upgrade-item-card";

        if (selectedUpgradeItem?.id === item.id) {
            card.classList.add("selected");
        }

        const image = document.createElement("img");
        image.src = item.image_url || "";
        image.alt = item.item_name;
        image.onerror = () => image.style.display = "none";

        const name = document.createElement("strong");
        name.textContent = item.item_name;

        const price = document.createElement("p");
        price.textContent = `${item.market_price_coins} монет`;

        card.append(image, name, price);

        card.addEventListener("click", () => {
            if (upgradeSpinning) return;

            selectedUpgradeItem = item;
            selectedUpgradeTarget = null;

            renderUpgradeInventory();
            renderUpgradeTargets();
            updateUpgradePreview();
        });

        container.appendChild(card);
    });
}

// Отображение целей апгрейда

function renderUpgradeTargets() {
    const container = document.getElementById("upgrade-targets");
    container.innerHTML = "";

    if (!selectedUpgradeItem) {
        container.textContent = "Сначала выбери свой предмет.";
        return;
    }

    const availableTargets = upgradeTargets.filter(item =>
        item.id !== selectedUpgradeItem.id &&
        Number(item.market_price_coins) >=
        Number(selectedUpgradeItem.market_price_coins)
    );

    if (availableTargets.length === 0) {
        container.textContent = "Нет подходящих предметов для апгрейда.";
        return;
    }

    availableTargets.forEach(item => {
        const card = document.createElement("button");
        card.type = "button";
        card.className = "upgrade-item-card";

        if (selectedUpgradeTarget?.id === item.id) {
            card.classList.add("selected");
        }

        const image = document.createElement("img");
        image.src = item.image_url || "";
        image.alt = item.item_name;
        image.onerror = () => image.style.display = "none";

        const name = document.createElement("strong");
        name.textContent = item.item_name;

        const price = document.createElement("p");
        price.textContent = `${item.market_price_coins} монет`;

        card.append(image, name, price);

        card.addEventListener("click", () => {
            if (upgradeSpinning) return;

            selectedUpgradeTarget = item;

            renderUpgradeTargets();
            updateUpgradePreview();
        });

        container.appendChild(card);
    });
}

// Расчёт и отображение шанса

function calculateUpgradeChance() {
    if (!selectedUpgradeItem || !selectedUpgradeTarget) {
        return 0;
    }

    const sourcePrice = Number(
        selectedUpgradeItem.market_price_coins
    );

    const targetPrice = Number(
        selectedUpgradeTarget.market_price_coins
    );

    if (
        !Number.isFinite(sourcePrice) ||
        !Number.isFinite(targetPrice) ||
        sourcePrice <= 0 ||
        targetPrice <= 0
    ) {
        return 0;
    }

    return Math.min(90, sourcePrice / targetPrice * 90);
}

function updateUpgradePreview() {
    const chanceElement = document.getElementById("upgrade-chance");
    const description = document.getElementById("upgrade-description");
    const startButton = document.getElementById("upgrade-start-button");
    const wheel = document.getElementById("upgrade-wheel");

    if (!selectedUpgradeItem || !selectedUpgradeTarget) {
        chanceElement.textContent = "0%";
        description.textContent =
            "Выбери два предмета для расчёта шанса.";

        startButton.disabled = true;

        wheel.style.setProperty("--chance", "0deg");
        resetUpgradeWheel();

        return;
    }

    const chance = calculateUpgradeChance();

    chanceElement.textContent = `${chance.toFixed(1)}%`;

    description.textContent =
        "При неудаче исходный предмет будет потерян.";

    wheel.style.setProperty(
        "--chance",
        `${chance * 3.6}deg`
    );

    startButton.disabled = upgradeSpinning;
}

// Анимация круговой рулетки

function spinUpgradeWheel(success, chance) {
    const wheel = document.getElementById("upgrade-wheel");

    // Размер зелёного сектора в градусах
    const winAngle = chance * 3.6;

    // Определяем центр нужного сектора
    let targetAngle;

    if (success) {
        // Центр зелёного сектора
        targetAngle = winAngle / 2;
    } else {
        // Центр красного сектора
        targetAngle = winAngle + (360 - winAngle) / 2;
    }

    // Несколько полных оборотов и остановка
    const fullRotations = 6;
    const finalRotation =
        fullRotations * 360 + (360 - targetAngle);

    wheel.style.transition = "none";
    wheel.style.transform = "rotate(0deg)";

    // Даём браузеру применить начальное положение
    return new Promise(resolve => {
        requestAnimationFrame(() => {
            requestAnimationFrame(() => {
                wheel.style.transition =
                    "transform 6s cubic-bezier(0.12, 0.75, 0.12, 1)";

                wheel.style.transform =
                    `rotate(${finalRotation}deg)`;

                wheel.addEventListener(
                    "transitionend",
                    () => resolve(),
                    { once: true }
                );

                // Запасной вариант, если событие не сработало
                setTimeout(resolve, 6500);
            });
        });
    });
}

// Запуск апгрейда

async function startUpgrade() {
    if (
        !selectedUpgradeItem ||
        !selectedUpgradeTarget ||
        upgradeSpinning
    ) {
        return;
    }

    if (!confirm(
        "При неудаче исходный предмет будет потерян. Продолжить?"
    )) {
        return;
    }

    const button = document.getElementById("upgrade-start-button");
    const message = document.getElementById("upgrade-message");

    const chance = calculateUpgradeChance();

    upgradeSpinning = true;
    button.disabled = true;
    message.className = "";
    message.textContent = "Сервер определяет результат...";

    try {
        // Сначала отправляем запрос серверу.
        // Именно сервер определяет победу или проигрыш.
        const data = await apiRequest("/api/upgrade", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                inventory_id: selectedUpgradeItem.inventory_id,
                target_item_id: selectedUpgradeTarget.id
            })
        });

        if (typeof data.success !== "boolean") {
            throw new Error("Сервер вернул некорректный результат апгрейда.");
        }

        message.textContent = "Рулетка вращается...";

        // Колесо только показывает результат, полученный от сервера.
        await spinUpgradeWheel(data.success, chance);

        if (data.success) {
            const itemName =
                data.target_item?.item_name || selectedUpgradeTarget.item_name;

            message.className = "success";
            message.textContent =
                `🎉 Успех! Ты получил предмет: ${itemName}`;
        } else {
            message.className = "failure";
            message.textContent =
                "😔 Неудача! Исходный предмет потерян.";
        }

        await loadProfile();
        await loadInventory();
        await loadHistory();

        // Обновляем список предметов, но сохраняем сообщение результата
        const resultMessage = message.textContent;
        const resultClass = message.className;

        await loadUpgradeItems();

        message.textContent = resultMessage;
        message.className = resultClass;

    } catch (error) {
        message.className = "failure";
        message.textContent = error.message;

    } finally {
        upgradeSpinning = false;

        // После завершения нужно заново выбрать предметы
        button.disabled =
            !selectedUpgradeItem || !selectedUpgradeTarget;
    }
}
