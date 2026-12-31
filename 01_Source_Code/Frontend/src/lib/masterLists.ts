"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  CategoryItem,
  CategoryListResponse,
  DepartmentItem,
  DepartmentListResponse,
} from "@/lib/types";

interface MasterListsSnapshot {
  departments: DepartmentItem[];
  categories: CategoryItem[];
  expiresAtMs: number;
}

const MASTER_CACHE_TTL_MS = 5 * 60 * 1000;
const masterCache = new Map<string, MasterListsSnapshot>();
const inflightDepts = new Map<string, Promise<DepartmentItem[]>>();
const inflightCats = new Map<string, Promise<CategoryItem[]>>();

export function invalidateMasterListsCache(): void {
  masterCache.clear();
  inflightDepts.clear();
  inflightCats.clear();
}

export async function loadCachedDepartments(token: string): Promise<DepartmentItem[]> {
  const cached = masterCache.get(token);
  if (cached && cached.departments.length > 0 && cached.expiresAtMs > Date.now()) {
    return cached.departments;
  }
  const existing = inflightDepts.get(token);
  if (existing) {
    return existing;
  }
  const promise = apiFetch<DepartmentListResponse>("/departments?limit=200", { token })
    .then((res) => {
      const prev = masterCache.get(token);
      masterCache.set(token, {
        departments: res.items,
        categories: prev?.categories ?? [],
        expiresAtMs: Date.now() + MASTER_CACHE_TTL_MS,
      });
      return res.items;
    })
    .finally(() => {
      inflightDepts.delete(token);
    });
  inflightDepts.set(token, promise);
  return promise;
}

export async function loadCachedCategories(token: string): Promise<CategoryItem[]> {
  const cached = masterCache.get(token);
  if (cached && cached.categories.length > 0 && cached.expiresAtMs > Date.now()) {
    return cached.categories;
  }
  const existing = inflightCats.get(token);
  if (existing) {
    return existing;
  }
  const promise = apiFetch<CategoryListResponse>("/categories?limit=200", { token })
    .then((res) => {
      const prev = masterCache.get(token);
      masterCache.set(token, {
        departments: prev?.departments ?? [],
        categories: res.items,
        expiresAtMs: Date.now() + MASTER_CACHE_TTL_MS,
      });
      return res.items;
    })
    .finally(() => {
      inflightCats.delete(token);
    });
  inflightCats.set(token, promise);
  return promise;
}

export function useMasterLists() {
  const { session } = useAuth();
  const token = session?.accessToken;
  const cached = token ? masterCache.get(token) : undefined;
  const [departments, setDepartments] = useState<DepartmentItem[]>(
    () => (cached && cached.expiresAtMs > Date.now() ? cached.departments : []),
  );
  const [categories, setCategories] = useState<CategoryItem[]>(
    () => (cached && cached.expiresAtMs > Date.now() ? cached.categories : []),
  );

  useEffect(() => {
    if (!token) return;
    let active = true;
    void Promise.all([
      loadCachedDepartments(token).catch(() => null),
      loadCachedCategories(token).catch(() => null),
    ]).then(([depts, cats]) => {
      if (!active) return;
      if (depts) setDepartments(depts);
      if (cats) setCategories(cats);
    });
    return () => {
      active = false;
    };
  }, [token]);

  const departmentName = useCallback(
    (code: string | null | undefined) =>
      departments.find((d) => d.department_code === code)?.department_name ?? code ?? null,
    [departments],
  );

  const categoryName = useCallback(
    (code: string, fallback?: string) =>
      categories.find((c) => c.category_code === code)?.category_name ?? fallback ?? code,
    [categories],
  );

  return { departments, categories, departmentName, categoryName };
}
