"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { getEmployees, type Employee } from "@/lib/api";

type EmployeeState = {
  employees: Employee[];
  status: "loading" | "success" | "error";
  error: string | null;
};

type EmployeeContextValue = EmployeeState & {
  reload: () => Promise<void>;
  replaceEmployee: (employee: Employee) => void;
  removeEmployee: (employeeId: number) => void;
};

const EmployeeContext = createContext<EmployeeContextValue | null>(null);

export function EmployeeProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<EmployeeState>({
    employees: [],
    status: "loading",
    error: null,
  });
  const requestId = useRef(0);

  const reload = useCallback(async () => {
    const currentRequest = ++requestId.current;
    setState((current) => ({ ...current, status: "loading", error: null }));

    try {
      const employees = await getEmployees();
      if (requestId.current === currentRequest) {
        setState({ employees, status: "success", error: null });
      }
    } catch (error: unknown) {
      if (requestId.current === currentRequest) {
        setState((current) => ({
          ...current,
          status: "error",
          error:
            error instanceof Error
              ? error.message
              : "Could not load voice employees.",
        }));
      }
    }
  }, []);

  const replaceEmployee = useCallback((employee: Employee) => {
    setState((current) => {
      if (!current.employees.some((item) => item.id === employee.id)) {
        return current;
      }
      return {
        employees: current.employees.map((item) =>
          item.id === employee.id ? employee : item,
        ),
        status: "success",
        error: null,
      };
    });
  }, []);

  const removeEmployee = useCallback((employeeId: number) => {
    setState((current) => ({
      employees: current.employees.filter((employee) => employee.id !== employeeId),
      status: "success",
      error: null,
    }));
  }, []);

  useEffect(() => {
    void reload();
    return () => {
      requestId.current += 1;
    };
  }, [reload]);

  return (
    <EmployeeContext.Provider value={{ ...state, reload, replaceEmployee, removeEmployee }}>
      {children}
    </EmployeeContext.Provider>
  );
}

export function useEmployees(): EmployeeContextValue {
  const context = useContext(EmployeeContext);
  if (!context) {
    throw new Error("useEmployees must be used inside EmployeeProvider.");
  }
  return context;
}
