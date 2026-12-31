const niftyForm = document.getElementById("nifty-observe");
const niftyStatus = document.getElementById("nifty-poll-status");

const pollDelay = 13000;
const maximumRetries = 3;
const maximumRetryDelay = 75000;
let retries = 0;
let scheduledPoll = null;
let inFlight = false;
let halted = false;

function setPollStatus(message) {
    if (niftyStatus) niftyStatus.textContent = message;
}

function stopPolling(message) {
    halted = true;
    if (scheduledPoll !== null) window.clearTimeout(scheduledPoll);
    scheduledPoll = null;
    setPollStatus(message);
}

function schedulePoll(delay) {
    if (halted || inFlight || scheduledPoll !== null) return;
    scheduledPoll = window.setTimeout(() => {
        scheduledPoll = null;
        void observeNifty();
    }, delay);
}

function retryAfterMs(response) {
    const value = response?.headers?.get("Retry-After");
    if (!value) return 0;
    if (/^\d+$/.test(value)) return Number(value) * 1000;
    const date = Date.parse(value);
    return Number.isFinite(date) ? Math.max(0, date - Date.now()) : 0;
}

function retryPoll(response) {
    if (halted) return;
    if (retries >= maximumRetries) {
        stopPolling("PAPER scan interrupted after retries. Refresh to inspect the latest session state and resume.");
        return;
    }
    const delay = Math.max(pollDelay * 2 ** retries, retryAfterMs(response));
    if (delay > maximumRetryDelay) {
        stopPolling("PAPER scan interrupted by server backoff. Refresh after the server is available.");
        return;
    }
    retries += 1;
    setPollStatus("PAPER observation interrupted. Retrying in " + Math.ceil(delay / 1000)
        + "s (" + retries + "/" + maximumRetries + ").");
    schedulePoll(delay);
}

async function observeNifty() {
    if (halted || inFlight) return;
    inFlight = true;
    let body;
    try {
        body = new FormData(niftyForm);
        body.set("action", "observe");
    } catch {
        inFlight = false;
        stopPolling("PAPER scan unavailable. Refresh to inspect the latest session state.");
        return;
    }

    let response;
    try {
        response = await fetch(niftyForm.getAttribute("action"), {
            method: "POST", body, credentials: "same-origin", redirect: "manual",
        });
    } catch {
        inFlight = false;
        retryPoll();
        return;
    }
    inFlight = false;
    if (halted) return;
    if (response.status === 204 && !response.redirected) {
        // A 204 is an acknowledgement, not proof that a quote cycle completed.
        halted = true;
        window.location.reload();
    } else if (!response.redirected && response.type !== "opaqueredirect"
            && (response.status === 429 || (response.status >= 500 && response.status <= 599))) {
        retryPoll(response);
    } else {
        stopPolling("PAPER scan interrupted. Refresh or sign in again to inspect the latest session state.");
    }
}

if (niftyForm) {
    niftyForm.addEventListener("submit", () => {
        stopPolling("Stopping PAPER monitoring.");
    });
    schedulePoll(pollDelay);
}
