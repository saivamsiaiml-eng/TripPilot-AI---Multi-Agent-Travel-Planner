"use client";

import { useEffect, useState, type FormEvent } from "react";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

const preferenceOptions = [
  "Food and cafes",
  "Culture",
  "Nature",
  "Relaxation",
  "Adventure",
];

type TripForm = {
  origin: string;
  destination: string;
  budget: string;
  currency: string;
  departure_date: string;
  return_date: string;
  travelers: string;
};

type Feedback = {
  kind: "error";
  message: string;
};

type FlightResult = {
  status: "not_configured";
  results_count: 0;
  message: string;
};

type PlaceListing = {
  name: string;
  category: string;
  kind: "activity" | "accommodation";
  latitude: number;
  longitude: number;
  osm_type?: "node" | "way" | "relation" | null;
  osm_id?: number | null;
  page_id?: number | null;
  source_url: string;
};

type PlaceSearchResult = {
  status: "available" | "no_results" | "unavailable";
  provider: "OpenStreetMap" | "Wikipedia";
  results_count: number;
  message: string;
  listings: PlaceListing[];
  attribution: string;
  license_url: string;
  license_name: string;
};

type BudgetAssessment = {
  status: "allowance_only";
  currency: string;
  budget_amount: string;
  trip_days: number;
  nights: number;
  travelers: number;
  per_traveler_budget: string;
  daily_allowance: string;
  daily_allowance_per_traveler: string;
  estimated_total: null;
  remaining_budget: null;
  message: string;
};

type ItineraryDay = {
  day_number: number;
  date: string;
  stops: PlaceListing[];
};

type ItineraryResult = {
  status: "draft" | "empty" | "unavailable";
  days: ItineraryDay[];
  message: string;
};

type TripPlanResult = {
  status: "partial";
  summary: string;
  flight: FlightResult;
  accommodation: PlaceSearchResult;
  activity: PlaceSearchResult;
  budget: BudgetAssessment;
  itinerary: ItineraryResult;
};

type PlannedTrip = Omit<TripForm, "budget" | "travelers"> & {
  budget: number;
  travelers: number;
  preferences: string[];
};

type AuthStatus = {
  authenticated: boolean;
  user_id?: string | null;
  provider?: "google" | "github" | null;
  email?: string | null;
  display_name?: string | null;
  csrf_token?: string | null;
};

type OAuthProviderStatus = {
  provider: "google" | "github";
  enabled: boolean;
};

type SavedTripSummary = {
  id: string;
  title: string;
  origin: string;
  destination: string;
  departure_date: string;
  return_date: string;
  budget: string;
  currency: string;
  created_at: string;
};

type SavedTripDetails = SavedTripSummary & {
  trip: Omit<TripForm, "budget" | "travelers"> & {
    budget: string;
    travelers: number;
    preferences: string[];
  };
  plan: TripPlanResult;
};

type TestCheckoutSession = {
  session_id: string;
  checkout_url: string;
  amount_total: 100;
  currency: "usd";
  mode: "test";
  trip_booking_created: false;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isFlightResult(value: unknown): value is FlightResult {
  return (
    isRecord(value) &&
    value.status === "not_configured" &&
    value.results_count === 0 &&
    typeof value.message === "string"
  );
}

function isPlaceListing(value: unknown): value is PlaceListing {
  if (
    !isRecord(value) ||
    typeof value.name !== "string" ||
    typeof value.category !== "string" ||
    (value.kind !== "activity" && value.kind !== "accommodation") ||
    typeof value.latitude !== "number" ||
    !Number.isFinite(value.latitude) ||
    typeof value.longitude !== "number" ||
    !Number.isFinite(value.longitude) ||
    typeof value.source_url !== "string"
  ) {
    return false;
  }

  const isOsmListing =
    (value.osm_type === "node" ||
      value.osm_type === "way" ||
      value.osm_type === "relation") &&
    typeof value.osm_id === "number" &&
    Number.isInteger(value.osm_id) &&
    /^https:\/\/www\.openstreetmap\.org\/(node|way|relation)\/\d+$/.test(
      value.source_url,
    );
  const isWikipediaListing =
    typeof value.page_id === "number" &&
    Number.isInteger(value.page_id) &&
    value.kind === "activity" &&
    /^https:\/\/en\.wikipedia\.org\/\?curid=\d+$/.test(value.source_url);

  return isOsmListing || isWikipediaListing;
}

function isPlaceSearchResult(
  value: unknown,
  kind: PlaceListing["kind"],
): value is PlaceSearchResult {
  const isOpenStreetMap =
    isRecord(value) && value.provider === "OpenStreetMap";
  const isWikipedia = isRecord(value) && value.provider === "Wikipedia";
  const validSource =
    (isOpenStreetMap &&
      value.attribution === "© OpenStreetMap contributors" &&
      value.license_url === "https://www.openstreetmap.org/copyright" &&
      value.license_name === "Open Database License") ||
    (isWikipedia &&
      kind === "activity" &&
      value.attribution === "Wikipedia contributors" &&
      value.license_url ===
        "https://en.wikipedia.org/wiki/Wikipedia:Reusing_Wikipedia_content" &&
      value.license_name === "CC BY-SA");

  if (
    !isRecord(value) ||
    (value.status !== "available" &&
      value.status !== "no_results" &&
      value.status !== "unavailable") ||
    !validSource ||
    typeof value.results_count !== "number" ||
    !Number.isInteger(value.results_count) ||
    value.results_count < 0 ||
    typeof value.message !== "string" ||
    !Array.isArray(value.listings) ||
    !value.listings.every(
      (listing) =>
        isPlaceListing(listing) &&
        listing.kind === kind &&
        (value.provider === "Wikipedia"
          ? typeof listing.page_id === "number"
          : typeof listing.osm_id === "number"),
    ) ||
    value.results_count !== value.listings.length
  ) {
    return false;
  }

  return (
    (value.status === "available" && value.results_count > 0) ||
    ((value.status === "no_results" || value.status === "unavailable") &&
      value.results_count === 0)
  );
}

function isBudgetAssessment(value: unknown): value is BudgetAssessment {
  return (
    isRecord(value) &&
    value.status === "allowance_only" &&
    typeof value.currency === "string" &&
    typeof value.budget_amount === "string" &&
    /^\d+(?:\.\d{1,2})?$/.test(value.budget_amount) &&
    typeof value.trip_days === "number" &&
    Number.isInteger(value.trip_days) &&
    value.trip_days >= 2 &&
    typeof value.nights === "number" &&
    value.nights === value.trip_days - 1 &&
    typeof value.travelers === "number" &&
    Number.isInteger(value.travelers) &&
    value.travelers >= 1 &&
    typeof value.per_traveler_budget === "string" &&
    /^\d+(?:\.\d{1,2})?$/.test(value.per_traveler_budget) &&
    typeof value.daily_allowance === "string" &&
    /^\d+(?:\.\d{1,2})?$/.test(value.daily_allowance) &&
    typeof value.daily_allowance_per_traveler === "string" &&
    /^\d+(?:\.\d{1,2})?$/.test(value.daily_allowance_per_traveler) &&
    value.estimated_total === null &&
    value.remaining_budget === null &&
    typeof value.message === "string"
  );
}

function isItineraryResult(value: unknown): value is ItineraryResult {
  if (
    !isRecord(value) ||
    (value.status !== "draft" &&
      value.status !== "empty" &&
      value.status !== "unavailable") ||
    typeof value.message !== "string" ||
    !Array.isArray(value.days)
  ) {
    return false;
  }

  const validDays = value.days.every(
    (day, index) =>
      isRecord(day) &&
      day.day_number === index + 1 &&
      typeof day.date === "string" &&
      /^\d{4}-\d{2}-\d{2}$/.test(day.date) &&
      Array.isArray(day.stops) &&
      day.stops.every(
        (stop) =>
          isPlaceListing(stop) &&
          stop.kind === "activity" &&
          typeof stop.osm_id === "number",
      ),
  );
  if (!validDays) {
    return false;
  }

  const hasStops = value.days.some(
    (day) => isRecord(day) && Array.isArray(day.stops) && day.stops.length > 0,
  );
  return (
    (value.status === "draft" && value.days.length > 0 && hasStops) ||
    (value.status === "empty" &&
      value.days.length > 0 &&
      !hasStops) ||
    (value.status === "unavailable" && value.days.length === 0)
  );
}

function isTripPlanResult(value: unknown): value is TripPlanResult {
  return (
    isRecord(value) &&
    value.status === "partial" &&
    typeof value.summary === "string" &&
    isFlightResult(value.flight) &&
    isPlaceSearchResult(value.accommodation, "accommodation") &&
    isPlaceSearchResult(value.activity, "activity") &&
    isBudgetAssessment(value.budget) &&
    isItineraryResult(value.itinerary)
  );
}

function isTestCheckoutSession(value: unknown): value is TestCheckoutSession {
  return (
    isRecord(value) &&
    typeof value.session_id === "string" &&
    /^cs_test_[A-Za-z0-9]+$/.test(value.session_id) &&
    typeof value.checkout_url === "string" &&
    value.amount_total === 100 &&
    value.currency === "usd" &&
    value.mode === "test" &&
    value.trip_booking_created === false
  );
}

function isAuthStatus(value: unknown): value is AuthStatus {
  return (
    isRecord(value) &&
    typeof value.authenticated === "boolean" &&
    (value.user_id === undefined ||
      value.user_id === null ||
      typeof value.user_id === "string") &&
    (value.provider === undefined ||
      value.provider === null ||
      value.provider === "google" ||
      value.provider === "github") &&
    (value.email === undefined ||
      value.email === null ||
      typeof value.email === "string") &&
    (value.display_name === undefined ||
      value.display_name === null ||
      typeof value.display_name === "string") &&
    (value.csrf_token === undefined ||
      value.csrf_token === null ||
      typeof value.csrf_token === "string")
  );
}

function isOAuthProviderStatus(
  value: unknown,
): value is OAuthProviderStatus {
  return (
    isRecord(value) &&
    (value.provider === "google" || value.provider === "github") &&
    typeof value.enabled === "boolean"
  );
}

function isSavedTripSummary(value: unknown): value is SavedTripSummary {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.title === "string" &&
    typeof value.origin === "string" &&
    typeof value.destination === "string" &&
    typeof value.departure_date === "string" &&
    typeof value.return_date === "string" &&
    typeof value.budget === "string" &&
    typeof value.currency === "string" &&
    typeof value.created_at === "string"
  );
}

function isSavedTripDetails(value: unknown): value is SavedTripDetails {
  const record = isRecord(value) ? value : null;
  if (!record) {
    return false;
  }
  const tripValue = record["trip"];
  const planValue = record["plan"];
  if (!isSavedTripSummary(record) || !isRecord(tripValue)) {
    return false;
  }
  const trip = tripValue;
  return (
    typeof trip.origin === "string" &&
    typeof trip.destination === "string" &&
    typeof trip.budget === "string" &&
    typeof trip.currency === "string" &&
    typeof trip.departure_date === "string" &&
    typeof trip.return_date === "string" &&
    typeof trip.travelers === "number" &&
    Array.isArray(trip.preferences) &&
    trip.preferences.every((item: unknown) => typeof item === "string") &&
    isTripPlanResult(planValue)
  );
}

function getApiErrorMessage(body: unknown): string | undefined {
  if (typeof body !== "object" || body === null || !("detail" in body)) {
    return undefined;
  }

  const { detail } = body;
  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail.flatMap((item) => {
      if (
        typeof item === "object" &&
        item !== null &&
        "msg" in item &&
        typeof item.msg === "string"
      ) {
        return [item.msg];
      }
      return [];
    });
    return messages.length > 0 ? messages.join(" ") : undefined;
  }

  return undefined;
}

export default function Home() {
  const [apiStatus, setApiStatus] = useState<
    "checking" | "online" | "offline"
  >("checking");
  const [apiIssue, setApiIssue] = useState("");
  const [form, setForm] = useState<TripForm>({
    origin: "",
    destination: "",
    budget: "",
    currency: "USD",
    departure_date: "",
    return_date: "",
    travelers: "1",
  });
  const [preferences, setPreferences] = useState<string[]>([]);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [tripPlan, setTripPlan] = useState<TripPlanResult | null>(null);
  const [plannedTrip, setPlannedTrip] = useState<PlannedTrip | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null);
  const [oauthProviders, setOauthProviders] = useState<
    OAuthProviderStatus[]
  >([]);
  const [authIssue, setAuthIssue] = useState("");
  const [authNotice, setAuthNotice] = useState("");
  const [savedTrips, setSavedTrips] = useState<SavedTripSummary[]>([]);
  const [selectedSavedTripId, setSelectedSavedTripId] = useState("");
  const [isSavingTrip, setIsSavingTrip] = useState(false);
  const [isLoadingSavedTrip, setIsLoadingSavedTrip] = useState(false);
  const [isDeletingSavedTrip, setIsDeletingSavedTrip] = useState(false);
  const [isSigningOut, setIsSigningOut] = useState(false);
  const [testCheckoutApproved, setTestCheckoutApproved] = useState(false);
  const [isStartingTestCheckout, setIsStartingTestCheckout] = useState(false);
  const [testCheckoutIssue, setTestCheckoutIssue] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function checkApi() {
      try {
        const response = await fetch(`${API_BASE_URL}/health`, {
          signal: controller.signal,
        });
        if (!response.ok) {
          throw new Error(`API responded with HTTP ${response.status}`);
        }
        setApiStatus("online");
        setApiIssue("");
      } catch (error) {
        if (controller.signal.aborted) {
          return;
        }
        setApiStatus("offline");
        setApiIssue(
          error instanceof Error ? error.message : "Unknown connection error",
        );
      }
    }

    void checkApi();
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams(window.location.search);
    const authResult = params.get("auth");
    if (authResult) {
      window.history.replaceState({}, "", window.location.pathname);
    }

    async function loadAccount() {
      try {
        const [providersResponse, authResponse] = await Promise.all([
          fetch(`${API_BASE_URL}/api/v1/auth/providers`, {
            credentials: "include",
            signal: controller.signal,
          }),
          fetch(`${API_BASE_URL}/api/v1/auth/me`, {
            credentials: "include",
            signal: controller.signal,
          }),
        ]);
        const providersBody: unknown = await providersResponse.json();
        const authBody: unknown = await authResponse.json();
        if (!providersResponse.ok || !Array.isArray(providersBody)) {
          throw new Error(
            getApiErrorMessage(providersBody) ??
              "Could not load sign-in provider settings.",
          );
        }
        if (!providersBody.every(isOAuthProviderStatus)) {
          throw new Error("The API returned invalid sign-in provider data.");
        }
        if (!authResponse.ok || !isAuthStatus(authBody)) {
          throw new Error(
            getApiErrorMessage(authBody) ??
              "Could not load the current sign-in status.",
          );
        }
        if (controller.signal.aborted) {
          return;
        }
        setOauthProviders(providersBody);
        setAuthStatus(authBody);
        if (authResult === "connected") {
          setAuthNotice("You are signed in. Your trips can now be saved.");
        } else if (authResult === "error") {
          setAuthIssue("Sign-in was not completed. Please try again.");
        }

        if (!authBody.authenticated) {
          setSavedTrips([]);
          return;
        }

        const tripsResponse = await fetch(
          `${API_BASE_URL}/api/v1/trips/saved`,
          {
            credentials: "include",
            signal: controller.signal,
          },
        );
        const tripsBody: unknown = await tripsResponse.json();
        if (
          !tripsResponse.ok ||
          !Array.isArray(tripsBody) ||
          !tripsBody.every(isSavedTripSummary)
        ) {
          throw new Error(
            getApiErrorMessage(tripsBody) ??
              "Could not load your saved trips.",
          );
        }
        if (!controller.signal.aborted) {
          setSavedTrips(tripsBody);
          setAuthIssue("");
        }
      } catch (error) {
        if (controller.signal.aborted) {
          return;
        }
        setAuthIssue(
          error instanceof Error
            ? error.message
            : "Could not load account information.",
        );
      }
    }

    void loadAccount();
    return () => controller.abort();
  }, []);

  function updateField<Key extends keyof TripForm>(
    field: Key,
    value: TripForm[Key],
  ) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  function togglePreference(preference: string) {
    setPreferences((current) =>
      current.includes(preference)
        ? current.filter((item) => item !== preference)
        : [...current, preference],
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFeedback(null);
    setTripPlan(null);
    setTestCheckoutApproved(false);
    setTestCheckoutIssue("");
    setIsSubmitting(true);

    try {
      const request: PlannedTrip = {
        ...form,
        budget: Number(form.budget),
        travelers: Number(form.travelers),
        preferences,
      };
      const response = await fetch(`${API_BASE_URL}/api/v1/trips/plan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
      });

      const body: unknown = await response.json();
      if (!response.ok) {
        throw new Error(
          getApiErrorMessage(body) ??
            `Trip validation failed with HTTP ${response.status}`,
        );
      }

      if (!isTripPlanResult(body)) {
        throw new Error("The API returned an invalid trip-plan response.");
      }

      setTripPlan(body);
      setPlannedTrip(request);
    } catch (error) {
      setFeedback({
        kind: "error",
        message:
          error instanceof Error
            ? error.message
            : "An unexpected error occurred while validating your trip.",
      });
    } finally {
      setIsSubmitting(false);
    }
  }

  async function saveCurrentTrip() {
    if (!plannedTrip || !tripPlan || !authStatus?.csrf_token) {
      setAuthIssue("Sign in again before saving this trip.");
      return;
    }
    setAuthIssue("");
    setAuthNotice("");
    setIsSavingTrip(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/v1/trips/saved`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": authStatus.csrf_token,
        },
        body: JSON.stringify({
          title: `${plannedTrip.destination.slice(0, 100)} · ${plannedTrip.departure_date}`,
          trip: plannedTrip,
          plan: tripPlan,
        }),
      });
      const body: unknown = await response.json();
      if (!response.ok) {
        throw new Error(
          getApiErrorMessage(body) ??
            `Saving this trip failed with HTTP ${response.status}`,
        );
      }
      if (!isSavedTripDetails(body)) {
        throw new Error("The API returned an invalid saved trip.");
      }
      setSelectedSavedTripId(body.id);
      setAuthNotice("Trip saved to your account.");
      const tripsResponse = await fetch(
        `${API_BASE_URL}/api/v1/trips/saved`,
        { credentials: "include" },
      );
      const tripsBody: unknown = await tripsResponse.json();
      if (
        !tripsResponse.ok ||
        !Array.isArray(tripsBody) ||
        !tripsBody.every(isSavedTripSummary)
      ) {
        throw new Error(
          getApiErrorMessage(tripsBody) ?? "Could not refresh saved trips.",
        );
      }
      setSavedTrips(tripsBody);
    } catch (error) {
      setAuthIssue(
        error instanceof Error ? error.message : "Could not save this trip.",
      );
    } finally {
      setIsSavingTrip(false);
    }
  }

  async function restoreSavedTrip(tripId: string) {
    setSelectedSavedTripId(tripId);
    if (!tripId) {
      return;
    }
    setAuthIssue("");
    setAuthNotice("");
    setIsLoadingSavedTrip(true);
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/trips/saved/${encodeURIComponent(tripId)}`,
        { credentials: "include" },
      );
      const body: unknown = await response.json();
      if (!response.ok) {
        throw new Error(
          getApiErrorMessage(body) ??
            `Loading this trip failed with HTTP ${response.status}`,
        );
      }
      if (!isSavedTripDetails(body)) {
        throw new Error("The API returned an invalid saved trip.");
      }
      setForm({
        origin: body.trip.origin,
        destination: body.trip.destination,
        budget: body.trip.budget,
        currency: body.trip.currency,
        departure_date: body.trip.departure_date,
        return_date: body.trip.return_date,
        travelers: String(body.trip.travelers),
      });
      setPreferences(body.trip.preferences);
      setPlannedTrip({
        ...body.trip,
        budget: Number(body.trip.budget),
        travelers: Number(body.trip.travelers),
      });
      setTripPlan(body.plan);
      setFeedback(null);
      setAuthNotice(`Loaded ${body.title}.`);
    } catch (error) {
      setAuthIssue(
        error instanceof Error ? error.message : "Could not load this trip.",
      );
    } finally {
      setIsLoadingSavedTrip(false);
    }
  }

  async function deleteSelectedTrip() {
    if (!selectedSavedTripId || !authStatus?.csrf_token) {
      return;
    }
    setAuthIssue("");
    setAuthNotice("");
    setIsDeletingSavedTrip(true);
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/trips/saved/${encodeURIComponent(
          selectedSavedTripId,
        )}`,
        {
          method: "DELETE",
          credentials: "include",
          headers: { "X-CSRF-Token": authStatus.csrf_token },
        },
      );
      if (!response.ok) {
        const body: unknown = await response.json();
        throw new Error(
          getApiErrorMessage(body) ??
            `Deleting this trip failed with HTTP ${response.status}`,
        );
      }
      setSavedTrips((current) =>
        current.filter((trip) => trip.id !== selectedSavedTripId),
      );
      setSelectedSavedTripId("");
      setAuthNotice("Saved trip deleted.");
    } catch (error) {
      setAuthIssue(
        error instanceof Error ? error.message : "Could not delete this trip.",
      );
    } finally {
      setIsDeletingSavedTrip(false);
    }
  }

  async function signOut() {
    if (!authStatus?.csrf_token) {
      setAuthIssue("Refresh your sign-in before signing out.");
      return;
    }
    setAuthIssue("");
    setIsSigningOut(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/v1/auth/logout`, {
        method: "POST",
        credentials: "include",
        headers: { "X-CSRF-Token": authStatus.csrf_token },
      });
      if (!response.ok) {
        const body: unknown = await response.json();
        throw new Error(
          getApiErrorMessage(body) ??
            `Sign-out failed with HTTP ${response.status}`,
        );
      }
      setAuthStatus({ authenticated: false });
      setSavedTrips([]);
      setSelectedSavedTripId("");
      setAuthNotice("You have signed out.");
    } catch (error) {
      setAuthIssue(
        error instanceof Error ? error.message : "Could not sign out.",
      );
    } finally {
      setIsSigningOut(false);
    }
  }

  async function startTestCheckout() {
    setTestCheckoutIssue("");
    setIsStartingTestCheckout(true);

    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/payments/test-checkout`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ user_approved: true }),
        },
      );
      const body: unknown = await response.json();
      if (!response.ok) {
        throw new Error(
          getApiErrorMessage(body) ??
            `Stripe test checkout failed with HTTP ${response.status}`,
        );
      }

      if (!isTestCheckoutSession(body)) {
        throw new Error("The API returned an invalid Stripe test session.");
      }

      const checkoutUrl = new URL(body.checkout_url);
      if (
        checkoutUrl.protocol !== "https:" ||
        checkoutUrl.hostname !== "checkout.stripe.com"
      ) {
        throw new Error("The API returned an untrusted Stripe checkout URL.");
      }

      window.location.assign(checkoutUrl.href);
    } catch (error) {
      setTestCheckoutIssue(
        error instanceof Error
          ? error.message
          : "Could not start the Stripe test checkout.",
      );
      setIsStartingTestCheckout(false);
    }
  }

  return (
    <main className="site-shell">
      <header className="site-header">
        <a className="brand" href="#" aria-label="TripPilot AI home">
          <span className="brand-mark" aria-hidden="true">
            TP
          </span>
          <span>
            <strong>TripPilot</strong>
            <small>AI TRAVEL PLANNER</small>
          </span>
        </a>
        <nav className="header-nav" aria-label="Main navigation">
          <a href="#planner">Plan a trip</a>
          <a href="#how-it-works">How it works</a>
        </nav>
        <span className="header-note">
          <span className="status-dot" aria-hidden="true" />
          Thoughtful travel starts here
        </span>
      </header>

      <section className="account-panel" aria-label="Account and saved trips">
        <div className="account-copy">
          <p className="step-label">YOUR TRIPPILOT ACCOUNT</p>
          <h2>
            {authStatus?.authenticated
              ? `Welcome${authStatus.display_name ? `, ${authStatus.display_name}` : ""}`
              : "Keep your trip plans together"}
          </h2>
          <p>
            Sign in with Google or GitHub to privately save and revisit trip
            planning snapshots. TripPilot does not access your Gmail inbox.
          </p>
        </div>
        <div className="account-controls">
          {authStatus?.authenticated ? (
            <>
              <div className="account-user">
                <span>
                  {authStatus.email ??
                    `${authStatus.provider ?? "OAuth"} account`}
                </span>
                <button
                  className="account-text-button"
                  disabled={isSigningOut}
                  onClick={() => void signOut()}
                  type="button"
                >
                  {isSigningOut ? "Signing out..." : "Sign out"}
                </button>
              </div>
              <div className="saved-trip-controls">
                <label className="visually-hidden" htmlFor="saved-trips">
                  Load a saved trip
                </label>
                <select
                  id="saved-trips"
                  onChange={(event) =>
                    void restoreSavedTrip(event.currentTarget.value)
                  }
                  value={selectedSavedTripId}
                >
                  <option value="">
                    {savedTrips.length > 0
                      ? `Saved trips (${savedTrips.length})`
                      : "No saved trips yet"}
                  </option>
                  {savedTrips.map((trip) => (
                    <option key={trip.id} value={trip.id}>
                      {trip.title}
                    </option>
                  ))}
                </select>
                {selectedSavedTripId && (
                  <button
                    className="account-text-button delete-trip-button"
                    disabled={isDeletingSavedTrip}
                    onClick={() => void deleteSelectedTrip()}
                    type="button"
                  >
                    {isDeletingSavedTrip ? "Deleting..." : "Delete"}
                  </button>
                )}
              </div>
              {isLoadingSavedTrip && (
                <p className="account-loading" role="status">
                  Loading saved trip...
                </p>
              )}
            </>
          ) : authStatus ? (
            <div className="oauth-buttons">
              {(["google", "github"] as const).map((provider) => {
                const providerStatus = oauthProviders.find(
                  (item) => item.provider === provider,
                );
                const enabled = providerStatus?.enabled ?? false;
                return (
                  <button
                    className="oauth-button"
                    disabled={!enabled}
                    key={provider}
                    onClick={() =>
                      window.open(
                        `${API_BASE_URL}/api/v1/auth/${provider}/login`,
                        "_self",
                      )
                    }
                    title={
                      enabled
                        ? `Continue with ${provider === "google" ? "Google" : "GitHub"}`
                        : "Configure OAuth credentials in the local backend environment."
                    }
                    type="button"
                  >
                    Continue with{" "}
                    {provider === "google" ? "Google" : "GitHub"}
                    {!enabled && <span> · Not configured</span>}
                  </button>
                );
              })}
            </div>
          ) : (
            <p className="account-loading" role="status">
              Checking sign-in options...
            </p>
          )}
        </div>
        {(authIssue || authNotice) && (
          <p
            className={`account-feedback ${authIssue ? "error" : "success"}`}
            role={authIssue ? "alert" : "status"}
          >
            {authIssue || authNotice}
          </p>
        )}
      </section>

      <section className="hero-section" aria-labelledby="hero-title">
        <div className="hero-copy">
          <p className="eyebrow">
            <span className="eyebrow-line" />
            A BETTER WAY TO GET AWAY
          </p>
          <h1 id="hero-title">
            Big trip energy.
            <br />
            <span>Grounded in your budget.</span>
          </h1>
          <p className="hero-description">
            Tell us what matters, and we&apos;ll help you shape a trip that
            makes room for more of it.
          </p>

          <div className="preview-card" aria-label="Trip planning preview">
            <div className="preview-heading">
              <span>YOUR TRIP, AT A GLANCE</span>
              <span className="preview-tag">PLANNING PREVIEW</span>
            </div>
            <div className="route-preview">
              <div className="route-stop">
                <span className="route-dot route-dot-start" />
                <span>
                  <small>FROM</small>
                  <strong>Your starting point</strong>
                </span>
              </div>
              <span className="route-connector" aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
              <div className="route-stop">
                <span className="route-dot route-dot-end" />
                <span>
                  <small>TO</small>
                  <strong>Somewhere wonderful</strong>
                </span>
              </div>
            </div>
            <div className="preview-divider" />
            <div className="preview-footer">
              <span>
                <small>THE PLAN</small>
                <strong>More meaning, less guesswork</strong>
              </span>
              <span className="balance-mark" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
            </div>
          </div>

          <p className="hero-footnote">
            No bookings or live searches happen in this preview.
          </p>
        </div>

        <section
          className="planner-card"
          id="planner"
          aria-labelledby="planner-title"
        >
          <div className="planner-heading">
            <div>
              <p className="step-label">LET&apos;S START WITH THE BASICS</p>
              <h2 id="planner-title">Where to next?</h2>
            </div>
            <span className="step-number" aria-hidden="true">
              01
            </span>
          </div>

          <form className="trip-form" onSubmit={handleSubmit}>
            <div className="field-grid">
              <label className="form-field">
                <span>Leaving from</span>
                <input
                  autoComplete="address-level2"
                  name="origin"
                  onChange={(event) =>
                    updateField("origin", event.currentTarget.value)
                  }
                  placeholder="City or airport"
                  required
                  value={form.origin}
                />
              </label>
              <label className="form-field">
                <span>Going to</span>
                <input
                  autoComplete="address-level2"
                  name="destination"
                  onChange={(event) =>
                    updateField("destination", event.currentTarget.value)
                  }
                  placeholder="Your dream destination"
                  required
                  value={form.destination}
                />
              </label>
            </div>

            <div className="field-grid">
              <label className="form-field">
                <span>Total trip budget</span>
                <div className="input-with-suffix">
                  <input
                    inputMode="decimal"
                    min="0.01"
                    name="budget"
                    onChange={(event) =>
                      updateField("budget", event.currentTarget.value)
                    }
                    placeholder="2,500"
                    required
                    step="0.01"
                    type="number"
                    value={form.budget}
                  />
                  <input
                    aria-label="Budget currency code"
                    className="currency-input"
                    maxLength={3}
                    name="currency"
                    onChange={(event) =>
                      updateField(
                        "currency",
                        event.currentTarget.value.toUpperCase(),
                      )
                    }
                    pattern="[A-Z]{3}"
                    title="Enter a three-letter currency code, such as USD."
                    value={form.currency}
                  />
                </div>
              </label>
              <label className="form-field">
                <span>Travelers</span>
                <input
                  max="12"
                  min="1"
                  name="travelers"
                  onChange={(event) =>
                    updateField("travelers", event.currentTarget.value)
                  }
                  required
                  type="number"
                  value={form.travelers}
                />
              </label>
            </div>

            <div className="field-grid">
              <label className="form-field">
                <span>Departure</span>
                <input
                  name="departure_date"
                  onChange={(event) =>
                    updateField("departure_date", event.currentTarget.value)
                  }
                  required
                  type="date"
                  value={form.departure_date}
                />
              </label>
              <label className="form-field">
                <span>Return</span>
                <input
                  name="return_date"
                  onChange={(event) =>
                    updateField("return_date", event.currentTarget.value)
                  }
                  required
                  type="date"
                  value={form.return_date}
                />
              </label>
            </div>

            <fieldset className="preference-fieldset">
              <legend>What do you want more of?</legend>
              <div className="preference-list">
                {preferenceOptions.map((preference) => (
                  <label className="preference-option" key={preference}>
                    <input
                      checked={preferences.includes(preference)}
                      onChange={() => togglePreference(preference)}
                      type="checkbox"
                    />
                    <span>{preference}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            {feedback && (
              <p
                className={`form-feedback ${feedback.kind}`}
                role={feedback.kind === "error" ? "alert" : "status"}
              >
                {feedback.message}
              </p>
            )}

            <div className="form-submit-row">
              <button className="submit-button" disabled={isSubmitting}>
                {isSubmitting
                  ? "Running local workflow..."
                  : "Run the planning workflow"}
                <span aria-hidden="true">-&gt;</span>
              </button>
              <p>
                {apiStatus === "online"
                  ? "API connected"
                  : apiStatus === "offline"
                    ? `API unavailable: ${apiIssue}`
                    : "Connecting to the TripPilot API..."}
              </p>
            </div>
          </form>

          {tripPlan && (
            <div
              aria-labelledby="planning-results-title"
              className="planning-results"
              role="region"
            >
              <div className="planning-results-heading">
                <p className="step-label">SUPERVISOR REPORT</p>
                <h3 id="planning-results-title">Planning workflow finished</h3>
                <p>{tripPlan.summary}</p>
              </div>
              {authStatus?.authenticated && plannedTrip && (
                <div className="saved-trip-actions">
                  <button
                    className="save-trip-button"
                    disabled={
                      isSavingTrip ||
                      !authStatus.csrf_token ||
                      authStatus.csrf_token.length === 0
                    }
                    onClick={() => void saveCurrentTrip()}
                    type="button"
                  >
                    {isSavingTrip ? "Saving trip..." : "Save this trip"}
                  </button>
                  <small>
                    Saves this itinerary snapshot to your account. It is not a
                    booking.
                  </small>
                </div>
              )}

              <div className="agent-result-grid">
                {[
                  {
                    name: "Flight agent",
                    status: "Unavailable",
                    message: tripPlan.flight.message,
                    listings: [],
                    provider: "No flight provider",
                  },
                  {
                    name: "Lodging map listings",
                    status:
                      tripPlan.accommodation.status === "available"
                        ? "OpenStreetMap data"
                        : tripPlan.accommodation.status === "unavailable"
                          ? "Search unavailable"
                          : "No results",
                    message: tripPlan.accommodation.message,
                    listings: tripPlan.accommodation.listings,
                    provider: tripPlan.accommodation.provider,
                  },
                  {
                    name:
                      tripPlan.activity.provider === "Wikipedia"
                        ? "Nearby travel references"
                        : "Activity map listings",
                    status:
                      tripPlan.activity.status === "available"
                        ? tripPlan.activity.provider === "Wikipedia"
                          ? "Wikipedia articles"
                          : "OpenStreetMap data"
                        : tripPlan.activity.status === "unavailable"
                          ? "Search unavailable"
                          : "No results",
                    message: tripPlan.activity.message,
                    listings: tripPlan.activity.listings,
                    provider: tripPlan.activity.provider,
                  },
                ].map(({ name, status, message, listings, provider }) => (
                  <article className="agent-result-card" key={name}>
                    <div className="agent-card-heading">
                      <h4>{name}</h4>
                      <span className="agent-status-pill">{status}</span>
                    </div>
                    <p>{message}</p>
                    <small>{provider}</small>
                    {listings.length > 0 && (
                      <ul className="place-list">
                        {listings.map((listing) => (
                          <li
                            className="place-list-item"
                            key={listing.source_url}
                          >
                            <span>
                              <strong>{listing.name}</strong>
                              <small>{listing.category}</small>
                            </span>
                            <a
                              href={listing.source_url}
                              rel="noreferrer"
                              target="_blank"
                            >
                              {listing.page_id ? "Article" : "Map"}
                            </a>
                          </li>
                        ))}
                      </ul>
                    )}
                  </article>
                ))}
              </div>
              <p className="osm-attribution">
                {[tripPlan.accommodation, tripPlan.activity]
                  .filter(
                    (source, index, sources) =>
                      sources.findIndex(
                        (candidate) =>
                          candidate.provider === source.provider &&
                          candidate.license_url === source.license_url,
                      ) === index,
                  )
                  .map((source) => (
                    <span key={source.provider}>
                      {source.provider} attribution:{" "}
                      <a
                        href={source.license_url}
                        rel="noreferrer"
                        target="_blank"
                      >
                        {source.attribution} · {source.license_name}
                      </a>{" "}
                    </span>
                  ))}
              </p>

              <div className="budget-result-card itinerary-result-card">
                <div className="agent-card-heading">
                  <h4>Day-by-day itinerary</h4>
                  <span className="agent-status-pill">
                    {tripPlan.itinerary.status === "draft"
                      ? "Draft"
                      : tripPlan.itinerary.status === "empty"
                        ? "No mapped stops"
                        : "Unavailable"}
                  </span>
                </div>
                <p>{tripPlan.itinerary.message}</p>
                {tripPlan.itinerary.days.length > 0 && (
                  <div className="itinerary-days">
                    {tripPlan.itinerary.days.map((day) => (
                      <article className="itinerary-day" key={day.date}>
                        <h5>
                          Day {day.day_number} · {day.date}
                        </h5>
                        {day.stops.length > 0 ? (
                          <ul className="place-list">
                            {day.stops.map((stop) => (
                              <li
                                className="place-list-item"
                                key={stop.source_url}
                              >
                                <span>
                                  <strong>{stop.name}</strong>
                                  <small>{stop.category}</small>
                                </span>
                                <a
                                  href={stop.source_url}
                                  rel="noreferrer"
                                  target="_blank"
                                >
                                  Map
                                </a>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="empty-itinerary-day">
                            No mapped activity stops for this day.
                          </p>
                        )}
                      </article>
                    ))}
                  </div>
                )}
              </div>

              <div className="budget-result-card">
                <div className="agent-card-heading">
                  <h4>Budget allowances</h4>
                  <span className="agent-status-pill">Allowance only</span>
                </div>
                <p>{tripPlan.budget.message}</p>
                <small>
                  Trip budget: {tripPlan.budget.currency}{" "}
                  {tripPlan.budget.budget_amount} · {tripPlan.budget.trip_days}{" "}
                  calendar days · {tripPlan.budget.nights} nights ·{" "}
                  {tripPlan.budget.travelers} travelers
                </small>
                <small>
                  Per traveler: {tripPlan.budget.currency}{" "}
                  {tripPlan.budget.per_traveler_budget}
                </small>
                <small>
                  Average per day: {tripPlan.budget.currency}{" "}
                  {tripPlan.budget.daily_allowance} total ·{" "}
                  {tripPlan.budget.currency}{" "}
                  {tripPlan.budget.daily_allowance_per_traveler} per traveler
                </small>
              </div>

              <section
                aria-labelledby="test-checkout-title"
                className="budget-result-card stripe-test-card"
              >
                <div className="agent-card-heading">
                  <h4 id="test-checkout-title">Stripe test checkout</h4>
                  <span className="agent-status-pill">Sandbox only</span>
                </div>
                <p>
                  This separate $1.00 USD test transaction is only for
                  demonstrating Stripe Checkout. It is not a trip price, does
                  not pay for this itinerary, and does not create a booking.
                  Stripe test transactions do not move funds.
                </p>
                <label className="test-checkout-approval">
                  <input
                    checked={testCheckoutApproved}
                    disabled={isStartingTestCheckout}
                    onChange={(event) => {
                      setTestCheckoutApproved(event.currentTarget.checked);
                      setTestCheckoutIssue("");
                    }}
                    type="checkbox"
                  />
                  <span>
                    I understand this is a standalone test, not a trip payment
                    or booking.
                  </span>
                </label>
                {testCheckoutIssue && (
                  <p className="form-feedback error" role="alert">
                    {testCheckoutIssue}
                  </p>
                )}
                <button
                  className="test-checkout-button"
                  disabled={
                    !testCheckoutApproved || isStartingTestCheckout
                  }
                  onClick={() => void startTestCheckout()}
                  type="button"
                >
                  {isStartingTestCheckout
                    ? "Connecting to Stripe..."
                    : "Open $1 Stripe test checkout"}
                </button>
                <small>
                  Requires STRIPE_SECRET_KEY=sk_test_... in the ignored root
                  .env file loaded by the backend. Live keys are rejected.
                </small>
              </section>
            </div>
          )}
        </section>
      </section>

      <section
        className="how-section"
        id="how-it-works"
        aria-labelledby="how-title"
      >
        <div className="how-heading">
          <p className="step-label">BUILT AROUND WHAT MATTERS TO YOU</p>
          <h2 id="how-title">A good trip starts with a good plan.</h2>
        </div>
        <div className="how-steps">
          <article>
            <span>01</span>
            <h3>Set your priorities</h3>
            <p>Share your dates, budget, and the experiences you care about.</p>
          </article>
          <article>
            <span>02</span>
            <h3>Explore mapped places</h3>
            <p>
              Review nearby map listings while flight fares and lodging prices
              remain unavailable.
            </p>
          </article>
          <article>
            <span>03</span>
            <h3>Stay in control</h3>
            <p>
              Review every plan. TripPilot does not make reservations or
              bookings.
            </p>
          </article>
        </div>
      </section>

      <footer className="site-footer">
        <a className="footer-brand" href="#">
          TripPilot AI
        </a>
        <p>
          TripPilot calculates budget allowances and drafts itinerary stops
          from OpenStreetMap. The standalone Stripe sandbox checkout is a $1
          integration test only; it is not a trip payment or booking.
        </p>
      </footer>
    </main>
  );
}
