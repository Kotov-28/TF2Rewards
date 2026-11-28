
    let userId = null;


    // Запуск приложения

    document.addEventListener("DOMContentLoaded", () => {
        login();
    });


    // Вход тестового пользователя

    async function login() {
        try {
            const response = await fetch("/api/demo/login");

            if (!response.ok) {
                throw new Error("Ошибка входа");
            }

            const data = await response.json();

            userId = data.user_id;

            document.getElementById("username").textContent =
                data.username;

            await loadProfile();
            await loadCases();
            await loadInventory();
            await loadHistory();

        } catch (error) {
            console.error(error);

            document.getElementById("cases-container").textContent =
                "Не удалось загрузить данные. Проверь работу сервера.";
        }
    }


    // Загрузка профиля

    async function loadProfile() {
        const response = await fetch(`/api/profile/${userId}`);

        if (!response.ok) {
            throw new Error("Не удалось загрузить профиль");
        }

        const user = await response.json();

        document.getElementById("coins").textContent = user.coins;
        document.getElementById("level").textContent = user.level;
        document.getElementById("xp").textContent = user.xp;

        document.getElementById("inventory-count").textContent =
            user.inventory_count;
    }
    // Выбранный кейс
    let selectedCase = null;


    // Загрузка кейсов

    async function loadCases() {
        const response = await fetch("/api/cases");

        if (!response.ok) {
            throw new Error("Не удалось загрузить кейсы");
        }

        const cases = await response.json();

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
            "Братский подгон": "В деревне жопу рвут.jpg",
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

            button.addEventListener("click", (event) => {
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

        // Кнопка возврата в каталог
        document.getElementById("back-to-cases").onclick = () => {
            document.querySelector(".cases.section").style.display = "";
            document.getElementById("case-page").style.display = "none";
        };

        // Кнопка открытия выбранного кейса
        document.getElementById("open-selected-case").onclick = () => {
            if (selectedCase) {
                openCase(selectedCase.id);
            }
        };
    }


    // Переход на страницу выбранного кейса

    async function openCasePage(item) {
        selectedCase = item;

        document.querySelector(".cases.section").style.display = "none";

        const page = document.getElementById("case-page");
        page.style.display = "block";

        document.getElementById("selected-case-name").textContent = item.name;
        document.getElementById("selected-case-description").textContent = item.description;

        document.getElementById("open-selected-case").textContent =
            `Открыть за ${item.price} монет`;

        await loadCaseItems(item.id);
    }


        // Загрузка предметов выбранного кейса

        async function loadCaseItems(caseId) {
            const container = document.getElementById("case-items-container");

            container.innerHTML = "<p>Загрузка предметов...</p>";

            try {
                const response = await fetch(`/api/cases/${caseId}/items`);

                if (!response.ok) {
                    throw new Error("Не удалось загрузить предметы");
                }

                const items = await response.json();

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
                    container.innerHTML = "<p>В этом кейсе пока нет предметов.</p>";
                }

            } catch (error) {
                console.error(error);
                container.innerHTML = "<p>Не удалось загрузить предметы.</p>";
            }
        }

// Открытие кейса с анимацией рулетки

async function openCase(caseId) {
    const button = document.getElementById("open-selected-case");
    const roulette = document.getElementById("case-roulette");

    if (!userId || !selectedCase) {
        return;
    }

    button.disabled = true;
    button.textContent = "Открываем кейс...";

    try {
        // Загружаем предметы кейса
        const itemsResponse = await fetch(`/api/cases/${caseId}/items`);

        if (!itemsResponse.ok) {
            throw new Error("Не удалось загрузить предметы");
        }

        const items = await itemsResponse.json();

        if (items.length === 0) {
            throw new Error("В кейсе нет предметов");
        }

        // Открываем кейс на сервере
        const response = await fetch(
            `/api/cases/${caseId}/open/${userId}`,
            {
                method: "POST"
            }
        );

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Ошибка открытия кейса");
        }

        // Показываем предмет в рулетке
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

        // Запускаем анимацию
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
                    // Показываем настоящий выпавший предмет
                    showItem(data.item);

                    roulette.style.borderColor = "#e5a52b";
                    roulette.style.boxShadow = "0 0 20px #e5a52b";

                    resolve();
                }
            }

            spin();
        });

        alert(`Поздравляем! Выпал предмет: ${data.item.item_name}`);

        // Обновляем данные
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

    document.getElementById("daily-button").addEventListener(
        "click",
        async () => {
            if (!userId) {
                return;
            }

            try {
                const response = await fetch(
                    `/api/daily/${userId}`,
                    {
                        method: "POST"
                    }
                );

                const data = await response.json();

                const message =
                    document.getElementById("daily-message");

                if (!response.ok) {
                    message.textContent = data.detail;
                    return;
                }

                message.textContent =
                    `Ты получил ${data.reward} монет! Серия: ${data.streak} дней.`;

                await loadProfile();

            } catch (error) {
                console.error(error);
                alert("Ошибка получения бонуса");
            }
        }
    );


    // Загрузка инвентаря

    async function loadInventory() {
        const response = await fetch(`/api/inventory/${userId}`);

        if (!response.ok) {
            throw new Error("Не удалось загрузить инвентарь");
        }

        const items = await response.json();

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
                `Стоимость: ${item.price} монет`;

            const button = document.createElement("button");
            button.textContent =
                `Продать за ${Math.floor(item.price * 0.7)} монет`;

            button.addEventListener("click", () => {
                sellItem(item.id);
            });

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
            const response = await fetch(
                `/api/inventory/${itemId}/sell/${userId}`,
                {
                    method: "POST"
                }
            );

            const data = await response.json();

            if (!response.ok) {
                alert(data.detail || "Ошибка продажи");
                return;
            }

            alert(
                `Ты получил ${data.earned_coins} монет!`
            );

            await loadProfile();
            await loadInventory();
            await loadHistory();

        } catch (error) {
            console.error(error);
            alert("Ошибка продажи предмета");
        }
    }


    // История операций

    async function loadHistory() {
        const response = await fetch(
            `/api/transactions/${userId}`
        );

        if (!response.ok) {
            throw new Error("Не удалось загрузить историю");
        }

        const transactions = await response.json();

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
