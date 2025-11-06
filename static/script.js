// Get modal and elements
const modal = document.getElementById("modal");
const loginBtn = document.getElementById("loginBtn");
const signupBtn = document.getElementById("signupBtn");
const closeBtn = document.querySelector(".close");
const modalTitle = document.getElementById("modalTitle");
const actionInput = document.getElementById("action");
const modalMessage = document.getElementById("modalMessage");

// Open modal with login
loginBtn.addEventListener("click", () => {
    modalTitle.textContent = "Login";
    actionInput.value = "login";
    modal.style.display = "block";
    modalMessage.style.display = "none";
});

// Open modal with signup
signupBtn.addEventListener("click", () => {
    modalTitle.textContent = "Signup";
    actionInput.value = "signup";
    modal.style.display = "block";
    modalMessage.style.display = "none";
});

// Close modal
closeBtn.addEventListener("click", () => {
    modal.style.display = "none";
});

// Close modal when clicking outside the content
window.addEventListener("click", (e) => {
    if (e.target == modal) {
        modal.style.display = "none";
    }
});

// Show modal automatically if server returned a message
window.addEventListener("DOMContentLoaded", () => {
    if (modalMessage && modalMessage.textContent.trim().length > 0) {
        modal.style.display = "block";
        modalMessage.style.display = "block";
    }
});
