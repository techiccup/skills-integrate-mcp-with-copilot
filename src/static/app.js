document.addEventListener("DOMContentLoaded", () => {
  const activitiesList = document.getElementById("activities-list");
  const signupForm = document.getElementById("signup-form");
  const messageDiv = document.getElementById("message");
  const signupDialog = document.getElementById("signup-dialog");
  const signupActivityName = document.getElementById("signup-activity-name");
  const searchInput = document.getElementById("activity-search");
  const categoryFilter = document.getElementById("category-filter");
  const sortSelect = document.getElementById("activity-sort");
  const loginButton = document.getElementById("teacher-login-button");
  const studentLoginButton = document.getElementById("student-login-button");
  const studentRegisterButton = document.getElementById("student-register-button");
  const studentProfileButton = document.getElementById("student-profile-button");
  const logoutButton = document.getElementById("logout-button");
  const loginDialog = document.getElementById("login-dialog");
  const loginForm = document.getElementById("teacher-login-form");
  const loginError = document.getElementById("login-error");
  const studentLoginDialog = document.getElementById("student-login-dialog");
  const studentLoginForm = document.getElementById("student-login-form");
  const studentLoginError = document.getElementById("student-login-error");
  const studentRegisterDialog = document.getElementById("student-register-dialog");
  const studentRegisterForm = document.getElementById("student-register-form");
  const studentRegisterError = document.getElementById("student-register-error");
  const verificationForm = document.getElementById("student-verification-form");
  const verificationError = document.getElementById("verification-error");
  const verificationMessage = document.getElementById("verification-message");
  const profileDialog = document.getElementById("student-profile-dialog");
  const profileForm = document.getElementById("student-profile-form");
  const profileError = document.getElementById("student-profile-error");
  const passwordForm = document.getElementById("student-password-form");
  const passwordError = document.getElementById("student-password-error");
  let teacherAuthenticated = false;
  let currentUser = null;
  let verificationEmail = "";
  let selectedActivity = null;
  let loadedActivities = {};

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[character]);
  }

  async function refreshAuthentication() {
    const response = await fetch("/auth/me");
    currentUser = await response.json();
    teacherAuthenticated = currentUser.role === "teacher";
    const authenticated = currentUser.authenticated;
    loginButton.classList.toggle("hidden", authenticated);
    studentLoginButton.classList.toggle("hidden", authenticated);
    studentRegisterButton.classList.toggle("hidden", authenticated);
    studentProfileButton.classList.toggle("hidden", currentUser.role !== "student");
    logoutButton.classList.toggle("hidden", !authenticated);
  }

  async function sendJson(url, method, payload) {
    const response = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    return { response, result };
  }

  function getStartTime(schedule) {
    const match = schedule.match(/(\d{1,2}):(\d{2})\s*(AM|PM)/i);
    if (!match) {
      return Number.MAX_SAFE_INTEGER;
    }

    let hours = Number(match[1]) % 12;
    if (match[3].toUpperCase() === "PM") {
      hours += 12;
    }
    return hours * 60 + Number(match[2]);
  }

  function renderActivities() {
    const query = searchInput.value.trim().toLocaleLowerCase();
    const category = categoryFilter.value;
    const activities = Object.entries(loadedActivities).filter(([name, details]) => {
      const matchesCategory = !category || details.category === category;
      const searchableText = [
        name,
        details.description,
        details.schedule,
        details.category,
      ].join(" ").toLocaleLowerCase();
      return matchesCategory && searchableText.includes(query);
    });

    activities.sort(([firstName, firstActivity], [secondName, secondActivity]) => {
      if (sortSelect.value === "time") {
        const timeDifference =
          getStartTime(firstActivity.schedule) -
          getStartTime(secondActivity.schedule);
        if (timeDifference !== 0) {
          return timeDifference;
        }
      }
      return firstName.localeCompare(secondName, undefined, { sensitivity: "base" });
    });

    activitiesList.replaceChildren();
    if (activities.length === 0) {
      const emptyState = document.createElement("p");
      emptyState.textContent = "No activities match your search and filters.";
      activitiesList.appendChild(emptyState);
      return;
    }

    activities.forEach(([name, details]) => {
      const activityCard = document.createElement("div");
      activityCard.className = "activity-card";

      const spotsLeft =
        details.max_participants - details.participants.length;

      const participantsHTML =
        details.participants.length > 0
          ? `<div class="participants-section">
              <h5>Participants:</h5>
              <ul class="participants-list">
                ${details.participants
                  .map(
                    (email) =>
                      `<li><span class="participant-email">${escapeHtml(email)}</span>${
                        teacherAuthenticated
                          ? `<button class="delete-btn" data-activity="${escapeHtml(name)}" data-email="${escapeHtml(email)}" aria-label="Unregister ${escapeHtml(email)}">Remove</button>`
                          : ""
                      }</li>`
                  )
                  .join("")}
              </ul>
            </div>`
          : `<p><em>No participants yet</em></p>`;

      activityCard.innerHTML = `
          <h4>${escapeHtml(name)}</h4>
          <p>${escapeHtml(details.description)}</p>
          <p><strong>Category:</strong> ${escapeHtml(details.category)}</p>
          <p><strong>Schedule:</strong> ${escapeHtml(details.schedule)}</p>
          <p><strong>Availability:</strong> ${spotsLeft} spots left</p>
          <div class="participants-container">
            ${participantsHTML}
          </div>
          ${
            teacherAuthenticated
              ? `<button class="register-btn" data-activity="${escapeHtml(name)}">Register student</button>`
              : ""
          }
        `;

      activitiesList.appendChild(activityCard);
    });

    document.querySelectorAll(".delete-btn").forEach((button) => {
      button.addEventListener("click", handleUnregister);
    });
    document.querySelectorAll(".register-btn").forEach((button) => {
      button.addEventListener("click", (event) => {
        selectedActivity = event.currentTarget.getAttribute("data-activity");
        signupActivityName.textContent = selectedActivity;
        signupDialog.showModal();
      });
    });
  }

  // Function to fetch activities from API
  async function fetchActivities() {
    try {
      const response = await fetch("/activities");
      if (!response.ok) {
        throw new Error("Unable to load activities");
      }
      loadedActivities = await response.json();
      const selectedCategory = categoryFilter.value;
      const categories = [...new Set(
        Object.values(loadedActivities).map((activity) => activity.category)
      )].sort((first, second) =>
        first.localeCompare(second, undefined, { sensitivity: "base" })
      );
      categoryFilter.replaceChildren(new Option("All categories", ""));
      categories.forEach((category) => {
        categoryFilter.add(new Option(category, category));
      });
      if (categories.includes(selectedCategory)) {
        categoryFilter.value = selectedCategory;
      }
      renderActivities();
    } catch (error) {
      activitiesList.innerHTML =
        "<p>Failed to load activities. Please try again later.</p>";
      console.error("Error fetching activities:", error);
    }
  }

  // Handle unregister functionality
  async function handleUnregister(event) {
    const button = event.target;
    const activity = button.getAttribute("data-activity");
    const email = button.getAttribute("data-email");

    try {
      const response = await fetch(
        `/activities/${encodeURIComponent(
          activity
        )}/unregister?email=${encodeURIComponent(email)}`,
        {
          method: "DELETE",
        }
      );

      const result = await response.json();

      if (response.ok) {
        messageDiv.textContent = result.message;
        messageDiv.className = "success";

        // Refresh activities list to show updated participants
        fetchActivities();
      } else {
        messageDiv.textContent = result.detail || "An error occurred";
        messageDiv.className = "error";
      }

      messageDiv.classList.remove("hidden");

      // Hide message after 5 seconds
      setTimeout(() => {
        messageDiv.classList.add("hidden");
      }, 5000);
    } catch (error) {
      messageDiv.textContent = "Failed to unregister. Please try again.";
      messageDiv.className = "error";
      messageDiv.classList.remove("hidden");
      console.error("Error unregistering:", error);
    }
  }

  // Handle form submission
  signupForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const email = document.getElementById("email").value;
    if (!selectedActivity) {
      messageDiv.textContent = "Select an activity before registering a student.";
      messageDiv.className = "error";
      return;
    }

    try {
      const response = await fetch(
        `/activities/${encodeURIComponent(
          selectedActivity
        )}/signup?email=${encodeURIComponent(email)}`,
        {
          method: "POST",
        }
      );

      const result = await response.json();

      if (response.ok) {
        messageDiv.textContent = result.message;
        messageDiv.className = "success";
        signupForm.reset();
        signupDialog.close();
        selectedActivity = null;

        // Refresh activities list to show updated participants
        fetchActivities();
      } else {
        messageDiv.textContent = result.detail || "An error occurred";
        messageDiv.className = "error";
      }

      messageDiv.classList.remove("hidden");

      // Hide message after 5 seconds
      setTimeout(() => {
        messageDiv.classList.add("hidden");
      }, 5000);
    } catch (error) {
      messageDiv.textContent = "Failed to sign up. Please try again.";
      messageDiv.className = "error";
      messageDiv.classList.remove("hidden");
      console.error("Error signing up:", error);
    }
  });

  loginButton.addEventListener("click", () => {
    loginError.classList.add("hidden");
    loginDialog.showModal();
  });

  document.getElementById("cancel-signup-button").addEventListener("click", () => {
    signupDialog.close();
    signupForm.reset();
    selectedActivity = null;
  });

  document.getElementById("cancel-login-button").addEventListener("click", () => {
    loginDialog.close();
  });

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(loginForm);
    loginError.classList.add("hidden");
    try {
      const response = await fetch("/auth/teacher/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: formData.get("username"),
          password: formData.get("password"),
        }),
      });
      const result = await response.json();
      if (!response.ok) {
        loginError.textContent = result.detail || "Unable to log in.";
        loginError.classList.remove("hidden");
        return;
      }

      loginDialog.close();
      loginForm.reset();
      await refreshAuthentication();
      await fetchActivities();
    } catch (error) {
      loginError.textContent = "Failed to log in. Please try again.";
      loginError.classList.remove("hidden");
      console.error("Error logging in:", error);
    }
  });

  studentLoginButton.addEventListener("click", () => {
    studentLoginError.classList.add("hidden");
    studentLoginDialog.showModal();
  });

  document.getElementById("cancel-student-login-button").addEventListener("click", () => {
    studentLoginDialog.close();
  });

  studentLoginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(studentLoginForm);
    studentLoginError.classList.add("hidden");
    try {
      const { response, result } = await sendJson("/auth/student/login", "POST", {
        email: formData.get("email"),
        password: formData.get("password"),
      });
      if (!response.ok) {
        studentLoginError.textContent = result.detail || "Unable to log in.";
        studentLoginError.classList.remove("hidden");
        return;
      }

      studentLoginDialog.close();
      studentLoginForm.reset();
      await refreshAuthentication();
      await fetchActivities();
    } catch (error) {
      studentLoginError.textContent = "Failed to log in. Please try again.";
      studentLoginError.classList.remove("hidden");
      console.error("Error logging in student:", error);
    }
  });

  studentRegisterButton.addEventListener("click", () => {
    studentRegisterError.classList.add("hidden");
    verificationError.classList.add("hidden");
    verificationMessage.textContent = "";
    studentRegisterForm.classList.remove("hidden");
    verificationForm.classList.add("hidden");
    studentRegisterDialog.showModal();
  });

  document.getElementById("cancel-student-register-button").addEventListener("click", () => {
    studentRegisterDialog.close();
  });

  studentRegisterForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(studentRegisterForm);
    studentRegisterError.classList.add("hidden");
    try {
      const { response, result } = await sendJson("/auth/student/register", "POST", {
        name: formData.get("name"),
        email: formData.get("email"),
        password: formData.get("password"),
      });
      if (!response.ok) {
        studentRegisterError.textContent = result.detail || "Unable to create account.";
        studentRegisterError.classList.remove("hidden");
        return;
      }

      verificationEmail = result.email;
      document.getElementById("verification-email").textContent = verificationEmail;
      studentRegisterForm.classList.add("hidden");
      verificationForm.classList.remove("hidden");
      studentRegisterForm.reset();
    } catch (error) {
      studentRegisterError.textContent = "Failed to create account. Please try again.";
      studentRegisterError.classList.remove("hidden");
      console.error("Error registering student:", error);
    }
  });

  verificationForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const code = new FormData(verificationForm).get("code");
    verificationError.classList.add("hidden");
    verificationMessage.textContent = "";
    try {
      const { response, result } = await sendJson("/auth/student/verify", "POST", {
        email: verificationEmail,
        code,
      });
      if (!response.ok) {
        verificationError.textContent = result.detail || "Unable to verify email.";
        verificationError.classList.remove("hidden");
        return;
      }

      studentRegisterDialog.close();
      verificationForm.reset();
      studentLoginDialog.showModal();
    } catch (error) {
      verificationError.textContent = "Failed to verify email. Please try again.";
      verificationError.classList.remove("hidden");
      console.error("Error verifying email:", error);
    }
  });

  document.getElementById("resend-verification-button").addEventListener("click", async () => {
    verificationError.classList.add("hidden");
    verificationMessage.textContent = "";
    try {
      const { response, result } = await sendJson(
        "/auth/student/resend-verification",
        "POST",
        { email: verificationEmail }
      );
      if (!response.ok) {
        verificationError.textContent = result.detail || "Unable to resend the code.";
        verificationError.classList.remove("hidden");
        return;
      }
      verificationMessage.textContent = result.message;
    } catch (error) {
      verificationError.textContent = "Failed to resend the code. Please try again.";
      verificationError.classList.remove("hidden");
      console.error("Error resending verification code:", error);
    }
  });

  studentProfileButton.addEventListener("click", () => {
    document.getElementById("profile-name").value = currentUser.name || "";
    document.getElementById("profile-email").value = currentUser.email || "";
    profileError.classList.add("hidden");
    passwordError.classList.add("hidden");
    profileDialog.showModal();
  });

  document.getElementById("cancel-student-profile-button").addEventListener("click", () => {
    profileDialog.close();
    profileForm.reset();
    passwordForm.reset();
  });

  profileForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(profileForm);
    profileError.classList.add("hidden");
    try {
      const { response, result } = await sendJson("/auth/student/profile", "PATCH", {
        name: formData.get("name"),
        email: formData.get("email"),
        current_password: formData.get("current_password"),
      });
      if (!response.ok) {
        profileError.textContent = result.detail || "Unable to update profile.";
        profileError.className = "error";
        return;
      }
      profileError.textContent = result.message;
      profileError.className = "success";
      await refreshAuthentication();
      document.getElementById("profile-current-password").value = "";
    } catch (error) {
      profileError.textContent = "Failed to update profile. Please try again.";
      profileError.className = "error";
      console.error("Error updating student profile:", error);
    }
  });

  passwordForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(passwordForm);
    passwordError.classList.add("hidden");
    try {
      const { response, result } = await sendJson("/auth/student/password", "POST", {
        current_password: formData.get("current_password"),
        new_password: formData.get("new_password"),
      });
      if (!response.ok) {
        passwordError.textContent = result.detail || "Unable to change password.";
        passwordError.className = "error";
        return;
      }
      passwordError.textContent = result.message;
      passwordError.className = "success";
      passwordForm.reset();
    } catch (error) {
      passwordError.textContent = "Failed to change password. Please try again.";
      passwordError.className = "error";
      console.error("Error changing student password:", error);
    }
  });

  logoutButton.addEventListener("click", async () => {
    try {
      const response = await fetch("/auth/logout", { method: "POST" });
      if (!response.ok) {
        throw new Error("Unable to log out");
      }
      await refreshAuthentication();
      await fetchActivities();
    } catch (error) {
      messageDiv.textContent = "Failed to log out. Please try again.";
      messageDiv.className = "error";
      messageDiv.classList.remove("hidden");
      console.error("Error logging out:", error);
    }
  });

  searchInput.addEventListener("input", renderActivities);
  categoryFilter.addEventListener("change", renderActivities);
  sortSelect.addEventListener("change", renderActivities);

  // Initialize app
  refreshAuthentication()
    .catch((error) => console.error("Error checking authentication:", error))
    .finally(fetchActivities);
});
