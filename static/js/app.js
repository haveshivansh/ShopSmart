document.addEventListener("DOMContentLoaded", () => {
  let cartCount = 0;
  const cartCountEl = document.getElementById("cartCount");
  const toast = document.getElementById("toastMessage");

  function showToast(message) {
    toast.textContent = message;
    toast.classList.add("show");
    window.setTimeout(() => toast.classList.remove("show"), 2200);
  }

  document.querySelectorAll(".heart-button").forEach((button) => {
    button.addEventListener("click", () => {
      const saved = button.classList.toggle("saved");
      button.textContent = saved ? "♥" : "♡";
      button.style.color = saved ? "#d45c55" : "";
      showToast(saved ? "Saved for later (demo)" : "Removed from saved items");
    });
  });

  document.getElementById("cartButton").addEventListener("click", () => {
    showToast(`Demo cart: ${cartCount} item(s). Full cart arrives in a later milestone.`);
  });
});
// ===== ShopSmart AI Chatbot =====

const chatToggle = document.getElementById("chatbot-toggle");
const chatWindow = document.getElementById("chatbot-window");
const chatClose = document.getElementById("chatbot-close");
const chatForm = document.getElementById("chatbot-form");
const chatInput = document.getElementById("chatbot-input");
const chatMessages = document.getElementById("chatbot-messages");

// Open chatbot
chatToggle.addEventListener("click", () => {
    chatWindow.style.display = "flex";
    chatToggle.style.display = "none";
    chatInput.focus();
});

// Close chatbot
chatClose.addEventListener("click", () => {
    chatWindow.style.display = "none";
    chatToggle.style.display = "block";
});

// Add message to chat
function addChatMessage(message, className) {
    const messageDiv = document.createElement("div");
    messageDiv.className = className;
    messageDiv.textContent = message.trim();

    chatMessages.appendChild(messageDiv);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    return messageDiv;
}

// Send message to AI
chatForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const message = chatInput.value.trim();

    if (!message) return;

    addChatMessage(message, "user-message");

    chatInput.value = "";
    chatInput.disabled = true;

    const sendButton = chatForm.querySelector("button");
    sendButton.disabled = true;

    const loadingMessage = addChatMessage(
        "Thinking...",
        "bot-message"
    );

    try {
        const response = await fetch("/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                message: message
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.reply || "Something went wrong.");
        }

        loadingMessage.textContent = data.reply;

        if (data.products && data.products.length > 0) {
    const productContainer = document.createElement("div");
    productContainer.className = "chat-product-list";

    data.products.forEach(product => {
        const card = document.createElement("div");
        card.className = "chat-product-card";

        const image = document.createElement("img");
        image.src = product.image || "";
        image.alt = product.name;
        
        const name = document.createElement("h4");
        name.textContent = product.name;

        const price = document.createElement("p");
        price.textContent = `₹${product.price}`;
        const description = document.createElement("p");
        description.textContent = product.description || "No description available.";
        description.className = "chat-product-description";

        const rating = document.createElement("p");
        rating.textContent = `⭐ ${product.rating || "N/A"}`;

        const link = document.createElement("a");
        link.href = product.url;
        link.textContent = "View Product";
        link.className = "chat-product-link";

        card.append(image, name, description, price, rating, link);
        productContainer.appendChild(card);
    });

    loadingMessage.appendChild(productContainer);
}

    } catch (error) {
        loadingMessage.textContent =
            "Sorry! I am unable to respond right now.";
        console.error("Chatbot error:", error);

    } finally {
        chatInput.disabled = false;
        sendButton.disabled = false;
        chatInput.focus();
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
});
