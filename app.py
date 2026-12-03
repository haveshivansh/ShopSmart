import os
import requests
import re

from flask import (
    Flask,
    render_template,
    request,
    jsonify,
    flash,
    redirect,
    url_for,
)

from flask_login import (
    LoginManager,
    login_user,
    logout_user,
    current_user,
    login_required,
)

from models import (
    db,
    User,
    Product,
    CartItem,
    WishlistItem,
    Order,
    OrderItem,
    BrowsingHistory,
)

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or os.urandom(32)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///shopsmart.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)

def get_personalized_recommendations(user_id, limit=8):
    """Generate personalized product recommendations."""

    category_scores = {}
    purchased_product_ids = set()
    viewed_product_ids = set()
    wishlisted_product_ids = set()

    # 1. Browsing history: +1 point per view
    browsing_history = (
        BrowsingHistory.query
        .filter_by(user_id=user_id)
        .order_by(BrowsingHistory.viewed_at.desc())
        .all()
    )

    for history in browsing_history:
        product = db.session.get(Product, history.product_id)

        if product:
            viewed_product_ids.add(product.id)
            category_scores[product.category] = (
                category_scores.get(product.category, 0) + 1
            )

    # 2. Wishlist: +3 points per saved product
    wishlist_items = WishlistItem.query.filter_by(
        user_id=user_id
    ).all()

    for item in wishlist_items:
        product = db.session.get(Product, item.product_id)

        if product:
            wishlisted_product_ids.add(product.id)
            category_scores[product.category] = (
                category_scores.get(product.category, 0) + 3
            )

    # 3. Purchase history: +5 points per purchased unit
    orders = Order.query.filter_by(user_id=user_id).all()

    for order in orders:
        for item in order.items:
            if item.product_id:
                purchased_product_ids.add(item.product_id)

                product = db.session.get(Product, item.product_id)

                if product:
                    category_scores[product.category] = (
                        category_scores.get(product.category, 0)
                        + 5 * item.quantity
                    )

    # 4. If no preferences exist, show highly rated products
    if not category_scores:
        return (
            Product.query
            .order_by(Product.rating.desc(), Product.id.desc())
            .limit(limit)
            .all()
        )

    # 5. Score and rank candidate products
    scored_products = []

    all_products = Product.query.all()

    for product in all_products:
        # Do not recommend products already purchased
        if product.id in purchased_product_ids:
            continue

        score = category_scores.get(product.category, 0)

        # Small rating bonus
        score += (product.rating or 0) * 0.1

        # Slightly lower priority for products already viewed
        if product.id in viewed_product_ids:
            score *= 0.7

        # Wishlist products receive a small extra boost
        if product.id in wishlisted_product_ids:
            score += 2

        if score > 0:
            scored_products.append((score, product))

    scored_products.sort(
        key=lambda item: (item[0], item[1].rating or 0),
        reverse=True
    )

    recommendations = []
    recommended_ids = set()

    for score, product in scored_products:
        if product.id not in recommended_ids:
            recommendations.append(product)
            recommended_ids.add(product.id)

        if len(recommendations) >= limit:
            break

    # 6. Fill any remaining slots with highly rated products
    if len(recommendations) < limit:
        fallback_products = (
            Product.query
            .order_by(Product.rating.desc(), Product.id.desc())
            .all()
        )

        for product in fallback_products:
            if (
                product.id not in recommended_ids
                and product.id not in purchased_product_ids
            ):
                recommendations.append(product)
                recommended_ids.add(product.id)

            if len(recommendations) >= limit:
                break

    return recommendations

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "home"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def seed_products_if_empty():
    """Populate a fresh deployment database with demo products."""
    if Product.query.count() > 0:
        app.logger.info("Product catalogue already contains products; skipping seed.")
        return

    api_url = "https://dummyjson.com/products?limit=100"
    try:
        response = requests.get(api_url, timeout=20)
        response.raise_for_status()
        products = response.json().get("products", [])

        for item in products:
            source_id = item.get("id")
            if not source_id:
                continue

            product = Product.query.filter_by(source_id=source_id).first()
            if product is None:
                product = Product(source_id=source_id)
                db.session.add(product)

            product.name = item.get("title", "Unnamed Product")
            product.category = item.get("category", "Other").title()
            product.brand = item.get("brand") or "Generic"
            product.price = float(item.get("price") or 0)
            product.old_price = (
                float(item["price"]) * 1.15
                if item.get("price") is not None else None
            )
            product.rating = float(item.get("rating") or 0)
            product.image_url = item.get("thumbnail") or ""
            product.description = item.get("description", "")
            product.stock = max(0, int(item.get("stock") or 0))
            product.source = "DummyJSON"

        db.session.commit()
        app.logger.info("Demo product seed completed: %s products received.", len(products))
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not seed demo products; app will continue starting.")


with app.app_context():
    db.create_all()
    seed_products_if_empty()

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("Please complete all fields.", "warning")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must be at least 8 characters.", "warning")
            return redirect(url_for("register"))

        existing_user = User.query.filter_by(email=email).first()

        if existing_user:
            flash("An account with this email already exists.", "warning")
            return redirect(url_for("register"))

        user = User(name=name, email=email)
        user.set_password(password)

        db.session.add(user)
        db.session.commit()

        login_user(user)
        flash("Account created successfully!", "success")
        return redirect(url_for("home"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if user and user.check_password(password):
            login_user(user)
            flash("Welcome back!", "success")
            return redirect(url_for("home"))

        flash("Invalid email or password.", "danger")

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have logged out successfully.", "success")
    return redirect(url_for("home"))

@app.route("/cart")
@login_required
def view_cart():
    items = CartItem.query.filter_by(
        user_id=current_user.id
    ).all()

    total = sum(
        item.product.price * item.quantity
        for item in items
    )

    return render_template(
        "cart.html",
        items=items,
        total=total
    )


@app.route("/cart/add/<int:product_id>", methods=["POST"])
@login_required
def add_to_cart(product_id):
    product = db.session.get(Product, product_id)

    if not product:
        flash("Product not found.", "danger")
        return redirect(url_for("home"))

    if product.stock <= 0:
        flash("This product is currently out of stock.", "warning")
        return redirect(url_for("home"))

    item = CartItem.query.filter_by(
        user_id=current_user.id,
        product_id=product.id
    ).first()

    if item:
        if item.quantity >= product.stock:
            flash("No more stock available.", "warning")
        else:
            item.quantity += 1
            db.session.commit()
            flash("Cart quantity updated.", "success")
    else:
        item = CartItem(
            user_id=current_user.id,
            product_id=product.id,
            quantity=1
        )
        db.session.add(item)
        db.session.commit()
        flash("Product added to your cart.", "success")

    return redirect(url_for("view_cart"))


@app.route("/cart/update/<int:item_id>", methods=["POST"])
@login_required
def update_cart(item_id):
    item = CartItem.query.filter_by(
        id=item_id,
        user_id=current_user.id
    ).first_or_404()

    try:
        quantity = int(request.form.get("quantity", "1"))
    except (ValueError, TypeError):
        flash("Invalid quantity.", "danger")
        return redirect(url_for("view_cart"))

    if quantity < 1:
        flash("Quantity must be at least 1.", "warning")
    elif quantity > item.product.stock:
        flash("Requested quantity exceeds available stock.", "warning")
    else:
        item.quantity = quantity
        db.session.commit()
        flash("Cart updated.", "success")

    return redirect(url_for("view_cart"))


@app.route("/cart/remove/<int:item_id>", methods=["POST"])
@login_required
def remove_from_cart(item_id):
    item = CartItem.query.filter_by(
        id=item_id,
        user_id=current_user.id
    ).first_or_404()

    db.session.delete(item)
    db.session.commit()

    flash("Product removed from cart.", "success")
    return redirect(url_for("view_cart"))


@app.route("/wishlist/toggle/<int:product_id>", methods=["POST"])
@login_required
def toggle_wishlist(product_id):
    product = db.session.get(Product, product_id)

    if not product:
        flash("Product not found.", "danger")
        return redirect(url_for("home"))

    item = WishlistItem.query.filter_by(
        user_id=current_user.id,
        product_id=product.id
    ).first()

    if item:
        db.session.delete(item)
        message = "Product removed from wishlist."
    else:
        item = WishlistItem(
            user_id=current_user.id,
            product_id=product.id
        )
        db.session.add(item)
        message = "Product saved to wishlist."

    db.session.commit()
    flash(message, "success")

    return redirect(request.referrer or url_for("home"))

@app.route("/wishlist")
@login_required
def view_wishlist():
    items = (
        WishlistItem.query
        .filter_by(user_id=current_user.id)
        .all()
    )

    return render_template(
        "wishlist.html",
        items=items
    )

@app.route("/checkout", methods=["POST"])
@login_required
def checkout():
    items = CartItem.query.filter_by(
        user_id=current_user.id
    ).all()

    if not items:
        flash("Your cart is empty.", "warning")
        return redirect(url_for("view_cart"))

    # Validate stock before creating the order.
    for item in items:
        if item.quantity < 1 or item.quantity > item.product.stock:
            flash(
                f"Stock issue for {item.product.name}. Please update your cart.",
                "warning"
            )
            return redirect(url_for("view_cart"))

    try:
        total = sum(
            item.product.price * item.quantity
            for item in items
        )

        order = Order(
            user_id=current_user.id,
            total_amount=total,
            status="Placed"
        )

        db.session.add(order)
        db.session.flush()

        for item in items:
            order_item = OrderItem(
                order_id=order.id,
                product_id=item.product_id,
                product_name=item.product.name,
                price=item.product.price,
                quantity=item.quantity
            )

            db.session.add(order_item)

            # Reduce available demo stock.
            item.product.stock -= item.quantity

            db.session.delete(item)

        db.session.commit()

        flash(f"Order #{order.id} placed successfully!", "success")
        return redirect(url_for("order_history"))

    except Exception:
        db.session.rollback()
        app.logger.exception("Checkout failed")
        flash("Could not place the order. Please try again.", "danger")
        return redirect(url_for("view_cart"))
@app.route("/orders")
@login_required
def order_history():
    orders = (
        Order.query
        .filter_by(user_id=current_user.id)
        .order_by(Order.created_at.desc())
        .all()
    )

    return render_template(
        "orders.html",
        orders=orders
    )

@app.route("/product/<int:product_id>")
def product_detail(product_id):
    product = db.session.get(Product, product_id)

    if not product:
        flash("Product not found.", "warning")
        return redirect(url_for("home"))

    # Record product view for logged-in users.
    if current_user.is_authenticated:
        history = BrowsingHistory(
            user_id=current_user.id,
            product_id=product.id
        )

        db.session.add(history)
        db.session.commit()

    related_products = (
        Product.query
        .filter(
            Product.category == product.category,
            Product.id != product.id
        )
        .limit(4)
        .all()
    )

    return render_template(
        "product_detail.html",
        product=product,
        related_products=related_products
    )

@app.route("/")
def home():
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "All").strip()

    products_query = Product.query

    if category and category != "All":
        products_query = products_query.filter(
            Product.category == category
        )

    if query:
        search_term = f"%{query}%"
        products_query = products_query.filter(
            db.or_(
                Product.name.ilike(search_term),
                Product.category.ilike(search_term),
                Product.description.ilike(search_term),
                Product.brand.ilike(search_term),
            )
        )

    products = products_query.order_by(Product.id.desc()).all()

    categories = [
        row[0]
        for row in db.session.query(Product.category)
        .distinct()
        .order_by(Product.category)
        .all()
    ]

    categories = ["All"] + categories

    recently_viewed = []

    if current_user.is_authenticated:
        recent_history = (
            BrowsingHistory.query
            .filter_by(user_id=current_user.id)
            .order_by(BrowsingHistory.viewed_at.desc())
            .limit(20)
            .all()
        )

        seen_product_ids = set()

        for history in recent_history:
            if history.product_id not in seen_product_ids:
                product = db.session.get(Product, history.product_id)

                if product:
                    recently_viewed.append(product)
                    seen_product_ids.add(history.product_id)

                if len(recently_viewed) >= 8:
                    break
        # Personalized recommendations
    recommended_products = []

    if current_user.is_authenticated:
        recommended_products = get_personalized_recommendations(
            current_user.id,
            limit=8
        )

    return render_template(
        "index.html",
        products=products,
        categories=categories,
        selected_category=category,
        query=query,
        total_products=Product.query.count(),
        recently_viewed=recently_viewed,
        recommended_products=recommended_products,
    )

@app.route("/api/products")
def api_products():
    products = Product.query.order_by(Product.name).all()

    return jsonify([
        product.to_dict()
        for product in products
    ])


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "database": "connected",
        "product_count": Product.query.count(),
    })


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "").strip()

    if not user_message:
        return jsonify({"reply": "Please enter a message."}), 400

    try:
        # Extract useful search words from customer message
        stop_words = {
            "the", "is", "are", "a", "an", "and", "or", "for",
            "me", "my", "i", "you", "your", "please", "show",
            "find", "suggest", "recommend", "want", "need",
            "have", "what", "which", "can", "could", "would",
            "do", "does", "with", "under", "below", "above",
            "less", "than", "within", "upto", "up", "to",
            "in", "on", "of", "at", "best", "good"
        }

        words = re.findall(r"[a-zA-Z0-9]+", user_message.lower())
        keywords = [
            word for word in words
            if word not in stop_words and len(word) > 1
        ]

        # Extract customer's budget
        budget_match = re.search(
            r"(?:under|below|less than|within|upto|up to|maximum|max)"
            r"\s*(?:₹|rs\.?|inr)?\s*(\d+(?:,\d{3})*(?:\.\d+)?)",
            user_message.lower()
        )

        products_query = Product.query.filter(Product.stock > 0)

        # Search actual products in ShopSmart database
        if keywords:
            search_conditions = []

            for word in keywords:
                pattern = f"%{word}%"

                search_conditions.extend([
                    Product.name.ilike(pattern),
                    Product.category.ilike(pattern),
                    Product.brand.ilike(pattern),
                    Product.description.ilike(pattern)
                ])

            products_query = products_query.filter(
                db.or_(*search_conditions)
            )

        if budget_match:
            budget = float(budget_match.group(1).replace(",", ""))
            products_query = products_query.filter(
                Product.price <= budget
            )

        matched_products = (
            products_query
            .order_by(Product.rating.desc())
            .limit(8)
            .all()
        )

        # Prepare real product information for AI
        product_context = ""

        if matched_products:
            product_context = "\n".join([
                (
                    f"Product: {p.name}\n"
                    f"Brand: {p.brand}\n"
                    f"Category: {p.category}\n"
                    f"Price: ₹{p.price}\n"
                    f"Rating: {p.rating}/5\n"
                    f"Available Stock: {p.stock}\n"
                    f"Description: {p.description}\n"
                )
                for p in matched_products
            ])
        elif keywords:
            product_context = (
                "No matching in-stock products were found "
                "in the ShopSmart catalogue."
            )
        else:
            product_context = (
                "No specific product search was detected. "
                "Answer general greetings and shopping questions normally."
            )

        system_prompt = f"""
You are ShopSmart's official AI shopping assistant.

You help customers explore products from the ShopSmart store.

IMPORTANT RULES:

1. Use the provided ShopSmart catalogue as your product information source.
2. Never invent product names, brands, prices, ratings or stock.
3. Recommend only products present in the provided catalogue.
4. Recommend only products with available stock.
5. Respect the customer's requested budget.
6. If no matching products are found, clearly say so.
7. Do not suggest products from outside brands or websites.
8. If the customer asks a general question, answer politely.
9. Use simple, friendly English.
10. Keep responses short and easy to understand.
11. Use numbered lists for multiple product suggestions.
12. Display actual prices using the ₹ symbol.
13. NEVER write product names, product descriptions, prices or ratings in your reply.
14. NEVER create numbered product lists.
15. Product details are shown separately in the website's product cards.
16. When products are available, reply with ONLY:
    "Here are some products matching your request:"
17. Do not repeat product information in your reply.

PRODUCTS FROM SHOPSMART DATABASE:

{product_context}

Only use the catalogue information above when discussing
specific ShopSmart products.
"""

        # Send product information and customer message to Groq
        groq_api_key = os.environ.get("GROQ_API_KEY")

        if not groq_api_key:
            raise Exception("Groq API key is not configured.")

        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {groq_api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": "openai/gpt-oss-20b",
                "messages": [
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": user_message
                    }
                ],
                "temperature": 0.5,
                "max_tokens": 500
            },
            timeout=60
        )

        response.raise_for_status()
        
        reply = response.json()["choices"][0]["message"]["content"]

        return jsonify({
    "reply": reply,
    "products": [
        {
            "id": p.id,
            "name": p.name,
            "brand": p.brand,
            "price": p.price,
            "rating": p.rating,
            "image": p.image_url,
            "stock": p.stock,
            "url": url_for(
                "product_detail",
                product_id=p.id
            )
        }
        for p in matched_products
    ]
})

    except requests.exceptions.RequestException:
        return jsonify({
            "reply": "Sorry! ShopSmart AI is temporarily unavailable."
        }), 503

    except Exception:
        app.logger.exception("Chatbot error")

        return jsonify({
            "reply": "Sorry! Something went wrong. Please try again."
        }), 500


if __name__ == "__main__":
    app.run(debug=True)