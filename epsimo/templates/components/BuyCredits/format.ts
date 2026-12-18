// Formatting and custom-amount math for the BuyCredits components.
// Every amount comes from GET /billing/catalog (Stripe prices); nothing here knows a price.

import type { CustomThreadsOffer, ThreadPriceTier } from '@/lib/api-client';

/** The UI text is English, so numbers and prices use US formats: "€9", "€0.08", "1,204.5". */
export const APP_LOCALE = 'en-US';

function currencyFormat(currency: string, options?: Intl.NumberFormatOptions): Intl.NumberFormat {
    return new Intl.NumberFormat(APP_LOCALE, { ...options, style: 'currency', currency: currency.toUpperCase() });
}

/** Decimals of the currency's smallest unit (2 for EUR cents, 0 for JPY). */
function minorDigits(currency: string): number {
    return currencyFormat(currency).resolvedOptions().maximumFractionDigits ?? 2;
}

/**
 * A Stripe amount (integer, smallest currency unit) as a price: "€5", "€24.90".
 * Whole amounts drop the decimals; the currency is never converted.
 */
export function formatPrice(minorAmount: number, currency: string): string {
    const digits = minorDigits(currency);
    const value = minorAmount / Math.pow(10, digits);
    const whole = Number.isInteger(value);
    return currencyFormat(currency, {
        minimumFractionDigits: whole ? 0 : digits,
        maximumFractionDigits: digits,
    }).format(value);
}

/** Price of one thread when `threads` threads cost `minorAmount`: "€0.07", "€0.075". */
export function formatPerThread(minorAmount: number, threads: number, currency: string): string {
    const digits = minorDigits(currency);
    return currencyFormat(currency, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits + 1,
    }).format(minorAmount / threads / Math.pow(10, digits));
}

/** Thread counts can be fractional (some models cost half a thread): "5,441", "12.5". */
export function formatThreads(value: number): string {
    return new Intl.NumberFormat(APP_LOCALE, { maximumFractionDigits: 1 }).format(value);
}

/** Whole number of threads typed by the user, or null when it is not one. */
export function parseThreads(raw: string): number | null {
    const text = raw.trim();
    if (!/^\d+$/.test(text)) return null;
    const n = Number(text);
    return Number.isSafeInteger(n) ? n : null;
}

export function inRange(offer: CustomThreadsOffer, n: number | null): n is number {
    return n !== null && n >= offer.min_threads && n <= offer.max_threads;
}

/** The tier a purchase of n threads falls in: the highest min_threads not above n. */
export function tierFor(offer: CustomThreadsOffer, n: number): ThreadPriceTier {
    const tiers = [...offer.tiers].sort((a, b) => a.min_threads - b.min_threads);
    let tier = tiers[0];
    for (const candidate of tiers) if (n >= candidate.min_threads) tier = candidate;
    return tier;
}

/** What backend2 charges for n threads: every thread at the rate of its tier. */
export function customTotal(offer: CustomThreadsOffer, n: number): number {
    return tierFor(offer, n).unit_amount * n;
}

/**
 * Volume pricing can make a bigger amount cheaper (the first threads of the next tier).
 * Returns that amount when it costs no more than n threads, so the modal can suggest it.
 */
export function betterDeal(offer: CustomThreadsOffer, n: number): { threads: number; amount: number } | null {
    const total = customTotal(offer, n);
    for (const tier of offer.tiers) {
        if (tier.min_threads <= n || tier.min_threads > offer.max_threads) continue;
        const amount = tier.unit_amount * tier.min_threads;
        if (amount <= total) return { threads: tier.min_threads, amount };
    }
    return null;
}
