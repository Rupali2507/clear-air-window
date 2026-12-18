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