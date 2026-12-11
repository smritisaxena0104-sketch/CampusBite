(function () {
  "use strict";

  const TOKEN_KEY = "campusbite.access-token";
  const configuredBase = window.CAMPUSBITE_CONFIG &&
    window.CAMPUSBITE_CONFIG.apiBaseUrl;
  const API_BASE_URL = String(configuredBase || "")
    .trim()
    .replace(/\/+$/, "");

  class ApiError extends Error {
    constructor(message, status, code) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.code = code || "";
    }
  }

  function getToken() {
    return window.sessionStorage.getItem(TOKEN_KEY);
  }

  function saveToken(token) {
    window.sessionStorage.setItem(TOKEN_KEY, token);
  }

  function clearSession() {
    window.sessionStorage.removeItem(TOKEN_KEY);
  }

  function errorMessage(payload, status) {
    if (payload && payload.error && payload.error.message) {
      return payload.error.message;
    }
    if (payload && typeof payload.detail === "string") {
      return payload.detail;
    }
    if (status === 422) {
      return "Some information is invalid. Check the form and try again.";
    }
    return "The request could not be completed.";
  }

  function redirectToLogin() {
    if (!window.location.pathname.endsWith("/dashboard.html")) {
      return;
    }
    window.location.replace("./login.html");
  }

  async function request(path, options) {
    const requestOptions = options || {};
    const headers = new Headers(requestOptions.headers || {});
    const token = getToken();

    headers.set("Accept", "application/json");
    if (token && requestOptions.auth !== false) {
      headers.set("Authorization", "Bearer " + token);
    }

    const fetchOptions = {
      ...requestOptions,
      headers,
      credentials: "omit"
    };
    delete fetchOptions.auth;
    delete fetchOptions.authRedirect;

    if (
      requestOptions.body !== undefined &&
      typeof requestOptions.body !== "string" &&
      !(requestOptions.body instanceof FormData)
    ) {
      fetchOptions.body = JSON.stringify(requestOptions.body);
      if (!headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
      }
    }

    let response;
    try {
      response = await fetch(API_BASE_URL + path, fetchOptions);
    } catch (error) {
      if (error && error.name === "AbortError") {
        throw error;
      }
      throw new ApiError(
        "CampusBite API is unreachable. Check the backend URL and try again.",
        0,
        "NETWORK_ERROR"
      );
    }

    let payload = null;
    if (response.status !== 204) {
      const contentType = response.headers.get("content-type") || "";
      try {
        payload = contentType.includes("application/json")
          ? await response.json()
          : await response.text();
      } catch (error) {
        throw new ApiError(
          "The server returned an unreadable response.",
          response.status,
          "INVALID_RESPONSE"
        );
      }
    }

    if (!response.ok) {
      if (response.status === 401 && token && requestOptions.authRedirect !== false) {
        clearSession();
        redirectToLogin();
      }
      throw new ApiError(
        errorMessage(payload, response.status),
        response.status,
        payload && payload.error && payload.error.code
      );
    }
    return payload;
  }

  window.CampusBiteApi = {
    request,
    getToken,
    saveToken,
    clearSession,
    hasSession: function () {
      return Boolean(getToken());
    },
    ApiError
  };
})();
