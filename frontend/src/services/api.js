import axios from "axios";

const API = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

export const compareGround = async (groundData) => {
  try {
    const response = await API.post("/compare", groundData);
    return response.data;
  } catch (error) {
    console.error("API Error:", error);
    throw error;
  }
};
// Local FastAPI exposes /compare-grounds. On AWS the same Lambda serves it at
// /compare, so Amplify sets VITE_MULTI_GROUND_PATH=/compare.
const MULTI_PATH = import.meta.env.VITE_MULTI_GROUND_PATH || "/compare-grounds";

export const compareGrounds = async (grounds) => {
  try {
    const response = await API.post(MULTI_PATH, { grounds });
    const data = response.data;

    if (data?.body) {
      return typeof data.body === "string" ? JSON.parse(data.body) : data.body;
    }
    return data;
  } catch (error) {
    console.error("API Error:", error);
    throw error;
  }
};
export const compareDemo = async () => {
  try {
    const response = await API.post(MULTI_PATH, { demo: true });
    const data = response.data;

    if (data?.body) {
      return typeof data.body === "string" ? JSON.parse(data.body) : data.body;
    }
    return data;
  } catch (error) {
    console.error("API Error:", error);
    throw error;
  }
};