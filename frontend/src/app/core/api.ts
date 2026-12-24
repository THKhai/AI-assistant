import { HttpClient, HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { catchError, firstValueFrom, from, switchMap, throwError } from 'rxjs';

/** On 401: try one cookie refresh, replay the request, else go to the server login page. */
export const refreshOn401: HttpInterceptorFn = (req, next) => {
  const http = inject(HttpClient);
  return next(req).pipe(catchError((err: HttpErrorResponse) => {
    if (err.status !== 401 || req.url.includes('/api/token/refresh')) return throwError(() => err);
    return from(firstValueFrom(http.post('/api/token/refresh', {}))).pipe(
      switchMap(() => next(req)),
      catchError(() => { window.location.href = '/login'; return throwError(() => err); }),
    );
  }));
};

/** Human-readable message from any failed call (FastAPI puts it in `detail`). */
export function errorText(err: unknown, fallback = 'That did not work. Try again.'): string {
  if (err instanceof HttpErrorResponse) {
    const d = err.error?.detail;
    if (typeof d === 'string') return d;
    if (err.status === 0) return 'Could not reach the server.';
    if (err.status === 429) return 'Daily limit reached. Try again tomorrow.';
  }
  return fallback;
}

/** Thin promise wrapper: components await data instead of juggling subscriptions. */
@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  get<T>(url: string): Promise<T> { return firstValueFrom(this.http.get<T>(url)); }
  post<T>(url: string, body: unknown = {}): Promise<T> { return firstValueFrom(this.http.post<T>(url, body)); }
  delete<T>(url: string): Promise<T> { return firstValueFrom(this.http.delete<T>(url)); }
}
