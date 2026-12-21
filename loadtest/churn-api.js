import http from "k6/http";
import { check, sleep } from "k6";

const BASE_URL = (__ENV.BASE_URL || "http://127.0.0.1").replace(/\/$/, "");

export const options = {
  stages: [
    { duration: "20s", target: 5 },
    { duration: "40s", target: 20 },
    { duration: "60s", target: 40 },
    { duration: "20s", target: 0 },
  ],
  thresholds: {
    http_req_failed: ["rate<0.05"],
    http_req_duration: ["p(95)<1000"],
  },
};

const contracts = ["month-to-month", "one-year", "two-year"];
const services = ["dsl", "fiber", "none"];

export default function () {
  const body = JSON.stringify({
    tenure_months: Math.floor(Math.random() * 121),
    monthly_charges: 1 + Math.random() * 999,
    contract: contracts[Math.floor(Math.random() * contracts.length)],
    internet_service: services[Math.floor(Math.random() * services.length)],
    support_calls: Math.floor(Math.random() * 51),
  });
  const response = http.post(`${BASE_URL}/predict`, body, {
    headers: { "Content-Type": "application/json" },
    timeout: "10s",
  });
  check(response, { "POST /predict returns 200": (r) => r.status === 200 });
  sleep(0.1);
}
