-- SETPOINT — схема бази даних (SQLite)

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY,
    category_id INTEGER REFERENCES categories(id),
    name        TEXT NOT NULL,
    price       REAL NOT NULL CHECK (price >= 0),
    old_price   REAL,
    spec1       TEXT,
    spec2       TEXT,
    image       TEXT,
    keywords    TEXT,
    description TEXT,
    usage       TEXT,
    facts       TEXT,
    popularity  INTEGER NOT NULL DEFAULT 0,
    in_stock    INTEGER NOT NULL DEFAULT 1,
    brand       TEXT,
    serving     TEXT,                            -- розмір порції, для якої вказано КБЖВ
    kcal        REAL,
    protein     REAL,
    fat         REAL,
    carbs       REAL,
    is_active   INTEGER NOT NULL DEFAULT 1       -- 0 = приховано в адмінці
);

-- Варіанти товару. Варіант is_default = 1 продається на вітрині:
-- його ціну й наявність адмінка копіює в products.price, old_price та in_stock.
CREATE TABLE IF NOT EXISTS product_variants (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    flavor     TEXT NOT NULL DEFAULT '',
    pack       TEXT NOT NULL,                    -- фасування: '900 г', '60 капсул'
    sku        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    price      REAL NOT NULL CHECK (price > 0),
    old_price  REAL,
    stock      INTEGER CHECK (stock >= 0),       -- NULL = без обліку залишку
    is_default INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_variants_product ON product_variants(product_id);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    phone         TEXT,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'user',  -- 'user' або 'admin'
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS orders (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_name  TEXT NOT NULL,
    customer_phone TEXT NOT NULL,
    customer_email TEXT,
    address        TEXT,
    np_city        TEXT,
    np_branch      TEXT,
    user_id        INTEGER REFERENCES users(id),
    promo_code     TEXT,
    discount       REAL NOT NULL DEFAULT 0,
    total          REAL NOT NULL,
    status         TEXT NOT NULL DEFAULT 'new',
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS order_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity   INTEGER NOT NULL CHECK (quantity > 0),
    unit_price REAL NOT NULL
);

-- Кожен рядок нового замовлення зменшує залишок варіанта, який продається на вітрині
CREATE TRIGGER IF NOT EXISTS trg_order_items_stock AFTER INSERT ON order_items
BEGIN
    UPDATE product_variants SET stock = MAX(0, stock - NEW.quantity)
     WHERE product_id = NEW.product_id AND is_default = 1 AND stock IS NOT NULL;
    UPDATE products SET in_stock = 0
     WHERE id = NEW.product_id
       AND EXISTS (SELECT 1 FROM product_variants
                   WHERE product_id = NEW.product_id AND is_default = 1 AND stock = 0);
END;

CREATE TABLE IF NOT EXISTS reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    author     TEXT NOT NULL,
    rating     INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_reviews_product ON reviews(product_id);

CREATE TABLE IF NOT EXISTS promo_codes (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    code             TEXT NOT NULL UNIQUE,
    discount_percent INTEGER NOT NULL CHECK (discount_percent BETWEEN 1 AND 90),
    email            TEXT,                       -- кому видано (підписник)
    used_order_id    INTEGER REFERENCES orders(id),
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    used_at          TEXT
);

CREATE TABLE IF NOT EXISTS subscribers (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    email      TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Категорії: UPSERT оновлює назви й у вже створеній базі
INSERT INTO categories (id, name) VALUES
    (1, 'Протеїн'), (2, 'Креатин і енергія'), (3, 'Гідратація'), (4, 'БАДи'), (5, 'Набори')
ON CONFLICT(id) DO UPDATE SET name = excluded.name;

-- Стартові товари, ціни в гривнях. Якщо товар уже є в базі, рядок пропускається:
-- далі товари змінюють в адмінці, і перезапуск сервера ці правки не затирає.
INSERT INTO products (id, category_id, name, price, old_price, spec1, spec2, image, popularity, keywords) VALUES
    (1, 1, 'Сироватковий ізолят', 1999, NULL, '25 г протеїну · 110 калорій · легко розчиняється', '30 порцій / 900 г · Шоколад', 'img/whey-isolate.jpg', 100, 'whey протеїн білок сироватка сироватковий ізолят шоколад'),
    (2, 2, 'Моногідрат креатину', 1149, NULL, '5 г чистого креатину · один складник', '60 порцій / 300 г · Без смаку', 'img/creatine.jpg', 95, 'creatine креатин сила результат'),
    (3, 2, 'Передтренувальний комплекс / Фокус', 1599, NULL, '200 мг кофеїну · 6 г L-цитруліну', '30 порцій / 360 г · Кислий лайм', 'img/pre-focus.jpg', 90, 'pre workout preworkout предтрен передтрен кофеїн енергія фокус цитрулін'),
    (4, 3, 'Електроліти / 04', 999, NULL, '1 000 мг натрію · без цукру', '30 стіків / 180 г · Лимон та сіль', 'img/electrolytes.jpg', 85, 'electrolytes електроліти вода натрій гідратація лимон'),
    (5, 1, 'Рослинний протеїн', 1849, NULL, '24 г рослинного протеїну · суміш гороху та рису', '30 порцій / 900 г · Ваніль з овсом', 'img/plant-protein.jpg', 80, 'vegan plant веган рослинний протеїн білок горох рис ваніль'),
    (6, 1, 'Казеїн / Повільне засвоєння', 1899, NULL, '25 г міцелярного казеїну · повільне засвоєння', '30 порцій / 900 г · Шоколад', 'img/casein.jpg', 75, 'casein казеїн протеїн білок ніч шоколад'),
    (7, 4, 'Омега / Щодня', 1099, NULL, '1 000 мг EPA + DHA · 2 м’які желатинові капсули', '30 порцій / 60 м’яких капсул · Без смаку', 'img/omega.jpg', 70, 'бади бад omega омега риб’ячий жир капсули'),
    (8, 4, 'Магній / Вечір', 899, NULL, '200 мг магнію · гліцинатна форма', '30 порцій / 60 капсул · Без смаку', 'img/magnesium.jpg', 65, 'бади бад magnesium магній сон вечір капсули'),
    (9, 5, 'Силовий набір', 2999, 3749, 'Сироватковий ізолят · Моногідрат креатину · Шейкер', 'Економія 20%', 'img/bundle.jpg', 0, 'набір комплект шейкер bundle сироватковий ізолят креатин')
ON CONFLICT(id) DO NOTHING;

-- Описи стартових товарів (лише якщо опису ще немає)
UPDATE products SET description = 'Ультрафільтрований сироватковий ізолят з мінімумом жирів і лактози. 25 г протеїну на порцію, розчиняється у воді чи молоці без грудочок. Основа для відновлення після тренувань і набору м’язової маси.', usage = 'Змішайте 1 мірну ложку (30 г) з 250–300 мл води або молока. Приймайте після тренування або між прийомами їжі.', facts = 'Порція|30 г;Протеїн|25 г;Калорії|110 ккал;Вуглеводи|2 г;Жири|0,5 г;BCAA|5,6 г' WHERE id = 1 AND description IS NULL;
UPDATE products SET description = 'Мікронізований моногідрат креатину — найбільш досліджена добавка для сили та потужності. Один складник, без смаку: легко додати до води, соку чи протеїнового коктейлю.', usage = '5 г (1 мірна ложка) щодня в будь-який час. Фаза завантаження не обов’язкова — головне регулярність.', facts = 'Порція|5 г;Креатину моногідрат|5 г;Порцій в упаковці|60;Смак|без смаку' WHERE id = 2 AND description IS NULL;
UPDATE products SET description = 'Передтренувальний комплекс для енергії та концентрації: кофеїн для бадьорості, L-цитрулін і бета-аланін для витривалості. Без штучних барвників.', usage = '1 мірну ложку (12 г) змішайте з 250 мл води за 20–30 хвилин до тренування. Не більше 1 порції на день, не приймайте ввечері.', facts = 'Порція|12 г;Кофеїн|200 мг;L-цитрулін|6 г;Бета-аланін|3,2 г;Смак|кислий лайм' WHERE id = 3 AND description IS NULL;
UPDATE products SET description = 'Електроліти у зручних стіках для гідратації під час тренувань, у спеку та в довгі дні. 1 000 мг натрію на порцію, без цукру.', usage = 'Розчиніть 1 стік у 500 мл води. Пийте під час або після тренування.', facts = 'Порція|1 стік (6 г);Натрій|1 000 мг;Калій|200 мг;Магній|60 мг;Цукор|0 г' WHERE id = 4 AND description IS NULL;
UPDATE products SET description = 'Рослинний протеїн із суміші гороху та рису з повним амінокислотним профілем. Без молочних продуктів — підходить веганам і людям з непереносимістю лактози.', usage = '1 мірна ложка (32 г) на 300 мл води або рослинного молока після тренування чи як перекус.', facts = 'Порція|32 г;Протеїн|24 г;Калорії|130 ккал;Вуглеводи|3 г;Жири|2 г' WHERE id = 5 AND description IS NULL;
UPDATE products SET description = 'Міцелярний казеїн повільного засвоєння: поступово постачає амінокислоти протягом кількох годин. Добре підходить на вечір або як ситний перекус.', usage = '1 мірна ложка (33 г) на 300 мл води чи молока ввечері або між прийомами їжі.', facts = 'Порція|33 г;Протеїн|25 г;Калорії|120 ккал;Кальцій|500 мг' WHERE id = 6 AND description IS NULL;
UPDATE products SET description = 'Омега-3 з високою концентрацією EPA та DHA у м’яких капсулах. Просте щоденне джерело омега-3 жирних кислот для тих, хто рідко їсть рибу.', usage = '2 капсули на день під час їди, запиваючи водою.', facts = 'Порція|2 капсули;EPA + DHA|1 000 мг;EPA|600 мг;DHA|400 мг' WHERE id = 7 AND description IS NULL;
UPDATE products SET description = 'Магній у формі гліцинату — м’який для травлення та добре засвоюється. Вечірній ритуал для завершення дня після інтенсивних тренувань.', usage = '2 капсули ввечері, за 30–60 хвилин до сну.', facts = 'Порція|2 капсули;Магній (гліцинат)|200 мг;Порцій в упаковці|30' WHERE id = 8 AND description IS NULL;
UPDATE products SET description = 'Силовий набір: сироватковий ізолят, моногідрат креатину та шейкер SETPOINT. Усе для щоденного прогресу — на 20% дешевше, ніж окремо.', usage = 'Щодня: 5 г креатину та 1–2 порції протеїну після тренування або між прийомами їжі.', facts = 'Сироватковий ізолят|900 г;Моногідрат креатину|300 г;Шейкер|700 мл;Економія|750 ₴' WHERE id = 9 AND description IS NULL;
