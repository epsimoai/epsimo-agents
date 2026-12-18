"use client";

// Buy threads for the signed-in Epsimo AI Agents account.
// What is on sale and every price come from GET /billing/catalog (backend2, Stripe prices), so the
// amount shown is the amount charged. Nothing here knows a pack size or a price.
// POST /billing/checkout returns a Stripe Checkout URL; the threads are added by backend2 once
// Stripe confirms the payment, never by this app.

import React, { useCallback, useEffect, useState } from 'react';
import {
    ApiError,
    billing,
    CUSTOM_PACK_ID,
    type BillingCatalog,
    type BillingStatus,
    type CheckoutRequest,
} from '@/lib/api-client';
import { useAuth } from '@/contexts/AuthContext';
import { Modal } from '@/components/ui/Modal/Modal';
import { Button } from '@/components/ui/Button/Button';
import { Input } from '@/components/ui/Input/Input';
import {
    betterDeal,
    customTotal,
    formatPerThread,
    formatPrice,
    formatThreads,
    inRange,
    parseThreads,
    tierFor,
} from './format';
import styles from './BuyCreditsModal.module.css';

interface BuyCreditsModalProps {
    isOpen: boolean;
    onClose: () => void;
}

type Selection =
    | { kind: 'pack'; id: string }
    | { kind: 'plan'; id: string }
    | { kind: 'custom' };

// Subscription statuses where the plan still exists in Stripe (backend2 refuses a second plan).
const LIVE_SUBSCRIPTION = ['active', 'trialing', 'past_due', 'unpaid', 'incomplete', 'paused'];

function errorText(err: unknown, fallback: string): string {
    // fetch() rejects with a TypeError ("Failed to fetch") when the API cannot be reached or
    // refuses this origin (CORS); an ApiError carries backend2's own message.
    if (err instanceof ApiError && err.message) return err.message;
    if (err instanceof TypeError) return 'Epsimo AI Agents could not be reached. Check your connection and try again.';
    return err instanceof Error && err.message ? err.message : fallback;
}

export const BuyCreditsModal: React.FC<BuyCreditsModalProps> = ({ isOpen, onClose }) => {
    const { isAuthenticated } = useAuth();
    const [catalog, setCatalog] = useState<BillingCatalog | null>(null);
    const [status, setStatus] = useState<BillingStatus | null>(null);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [loading, setLoading] = useState(false);
    const [attempt, setAttempt] = useState(0);
    const [selection, setSelection] = useState<Selection | null>(null);
    const [customRaw, setCustomRaw] = useState('');
    const [busy, setBusy] = useState(false);
    const [checkoutError, setCheckoutError] = useState<string | null>(null);

    useEffect(() => {
        if (!isOpen) return;
        const controller = new AbortController();
        setLoading(true);
        setLoadError(null);
        setCheckoutError(null);
        billing.catalog(controller.signal)
            .then((next) => {
                setCatalog(next);
                setSelection((prev) => prev ?? (next.packs[0] ? { kind: 'pack', id: next.packs[0].id } : null));
                setCustomRaw((prev) => prev || (next.custom ? String(next.custom.min_threads) : ''));
            })
            .catch((err) => {
                if (controller.signal.aborted) return;
                setLoadError(errorText(err, 'The offer could not be loaded.'));
            })
            .finally(() => {
                if (!controller.signal.aborted) setLoading(false);
            });
        // The current plan, if any (signed-in accounts only; a project API key cannot read it).
        if (isAuthenticated) {
            billing.status(controller.signal).then(setStatus).catch(() => setStatus(null));
        }
        return () => controller.abort();
    }, [isOpen, isAuthenticated, attempt]);

    const close = useCallback(() => {
        if (!busy) onClose();
    }, [busy, onClose]);

    const subscription = status?.subscription ?? null;
    const hasPlan = !!subscription && LIVE_SUBSCRIPTION.includes(subscription.status);
    const custom = catalog?.custom ?? null;
    const customThreads = parseThreads(customRaw);
    const customValid = !!custom && inRange(custom, customThreads);
    const isEmpty = !!catalog && catalog.packs.length === 0 && catalog.plans.length === 0 && !custom;

    // What the footer shows and what POST /billing/checkout receives for the selection.
    let total: string | null = null;
    let body: CheckoutRequest | null = null;
    if (catalog && selection?.kind === 'pack') {
        const pack = catalog.packs.find((p) => p.id === selection.id);
        if (pack) {
            total = formatPrice(pack.amount, pack.currency);
            body = { kind: 'pack', item_id: pack.id };
        }
    } else if (catalog && selection?.kind === 'plan') {
        const plan = catalog.plans.find((p) => p.id === selection.id);
        if (plan && !hasPlan) {
            total = `${formatPrice(plan.amount, plan.currency)} / ${plan.interval}`;
            body = { kind: 'plan', item_id: plan.id };
        }
    } else if (custom && selection?.kind === 'custom' && customValid) {
        total = formatPrice(customTotal(custom, customThreads), tierFor(custom, customThreads).currency);
        body = { kind: 'pack', item_id: CUSTOM_PACK_ID, threads: customThreads };
    }

    const handleCheckout = async () => {
        if (!body) return;
        setBusy(true);
        setCheckoutError(null);
        try {
            const session = await billing.checkout(body);
            if (!session?.url) throw new Error('Stripe did not return a checkout page. Try again.');
            window.location.href = session.url;
        } catch (err) {
            setCheckoutError(errorText(err, 'Checkout could not start. Try again.'));
            setBusy(false);
        }
    };

    const isSelected = (s: Selection) =>
        selection?.kind === s.kind && (s.kind === 'custom' || (selection as { id?: string }).id === s.id);

    const deal = custom && customValid ? betterDeal(custom, customThreads) : null;

    return (
        <Modal
            isOpen={isOpen}
            onClose={close}
            title="Buy threads"
            size="lg"
            footer={
                <div className={styles.footer}>
                    <div className={styles.total}>{total ? `Total: ${total}` : ''}</div>
                    <Button variant="ghost" onClick={close} disabled={busy}>
                        Cancel
                    </Button>
                    <Button onClick={handleCheckout} isLoading={busy} disabled={!body || !isAuthenticated}>
                        Continue to checkout
                    </Button>
                </div>
            }
        >
            <div className={styles.container}>
                {loading && !catalog && (
                    <div className={styles.state} role="status">
                        <span className={styles.spinner} aria-hidden="true" />
                        Loading what is on sale…
                    </div>
                )}

                {loadError && !catalog && (
                    <div className={styles.state} role="alert">
                        <p>{loadError}</p>
                        <Button variant="secondary" onClick={() => setAttempt((n) => n + 1)}>
                            Try again
                        </Button>
                    </div>
                )}

                {isEmpty && (
                    <div className={styles.state} role="status">
                        Threads are not on sale right now. Your threads keep working as usual.
                    </div>
                )}

                {catalog && !isEmpty && (
                    <>
                        {checkoutError && (
                            <p className={styles.error} role="alert">
                                {checkoutError}
                            </p>
                        )}
                        {!isAuthenticated && (
                            <p className={styles.note}>Sign in to buy threads for your Epsimo AI Agents account.</p>
                        )}

                        <p className={styles.lede}>
                            Every run of an agent uses threads. Pack threads never expire; monthly plan threads
                            reset each month.
                        </p>

                        {catalog.packs.length > 0 && (
                            <section className={styles.section}>
                                <h3 className={styles.sectionTitle}>Thread packs</h3>
                                <div className={styles.pricingGrid}>
                                    {catalog.packs.map((pack) => (
                                        <button
                                            type="button"
                                            key={pack.id}
                                            className={`${styles.pricingCard} ${isSelected({ kind: 'pack', id: pack.id }) ? styles.selectedCard : ''}`}
                                            aria-pressed={isSelected({ kind: 'pack', id: pack.id })}
                                            onClick={() => setSelection({ kind: 'pack', id: pack.id })}
                                        >
                                            <span className={styles.threads}>{formatThreads(pack.threads)}</span>
                                            <span className={styles.unit}>threads</span>
                                            <span className={styles.price}>{formatPrice(pack.amount, pack.currency)}</span>
                                            <span className={styles.perThread}>
                                                {formatPerThread(pack.amount, pack.threads, pack.currency)} per thread
                                            </span>
                                            {pack.description && <span className={styles.description}>{pack.description}</span>}
                                        </button>
                                    ))}
                                </div>
                            </section>
                        )}

                        {custom && (
                            <section className={styles.section}>
                                <h3 className={styles.sectionTitle}>Custom amount</h3>
                                <div
                                    className={`${styles.customCard} ${isSelected({ kind: 'custom' }) ? styles.selectedCard : ''}`}
                                    onClick={() => setSelection({ kind: 'custom' })}
                                >
                                    <Input
                                        type="number"
                                        inputMode="numeric"
                                        label="Number of threads"
                                        value={customRaw}
                                        min={custom.min_threads}
                                        max={custom.max_threads}
                                        step={1}
                                        onFocus={() => setSelection({ kind: 'custom' })}
                                        onChange={(e) => {
                                            setCustomRaw(e.target.value);
                                            setSelection({ kind: 'custom' });
                                        }}
                                        hint={`Between ${formatThreads(custom.min_threads)} and ${formatThreads(custom.max_threads)} threads. The more you buy, the less each thread costs.`}
                                        fullWidth
                                    />
                                    {customValid ? (
                                        <p className={styles.customPrice}>
                                            {formatPrice(customTotal(custom, customThreads), tierFor(custom, customThreads).currency)}
                                            {' '}({formatPrice(tierFor(custom, customThreads).unit_amount, tierFor(custom, customThreads).currency)} per thread)
                                        </p>
                                    ) : (
                                        <p className={styles.error}>
                                            Enter a whole number between {formatThreads(custom.min_threads)} and{' '}
                                            {formatThreads(custom.max_threads)}.
                                        </p>
                                    )}
                                    {deal && (
                                        <button
                                            type="button"
                                            className={styles.dealButton}
                                            onClick={() => {
                                                setCustomRaw(String(deal.threads));
                                                setSelection({ kind: 'custom' });
                                            }}
                                        >
                                            {formatThreads(deal.threads)} threads cost{' '}
                                            {formatPrice(deal.amount, tierFor(custom, deal.threads).currency)}: buy those instead
                                        </button>
                                    )}
                                    <ul className={styles.tiers}>
                                        {[...custom.tiers]
                                            .sort((a, b) => a.min_threads - b.min_threads)
                                            .map((tier) => (
                                                <li key={tier.min_threads}>
                                                    From {formatThreads(tier.min_threads)} threads:{' '}
                                                    {formatPrice(tier.unit_amount, tier.currency)} per thread
                                                </li>
                                            ))}
                                    </ul>
                                </div>
                            </section>
                        )}

                        {catalog.plans.length > 0 && (
                            <section className={styles.section}>
                                <h3 className={styles.sectionTitle}>Monthly plans</h3>
                                {hasPlan && subscription && (
                                    <p className={styles.note}>
                                        You have the {subscription.plan_name ?? 'current'} plan. Change or cancel it in
                                        Settings in Epsimo AI Agents.
                                    </p>
                                )}
                                <div className={styles.pricingGrid}>
                                    {catalog.plans.map((plan) => (
                                        <button
                                            type="button"
                                            key={plan.id}
                                            disabled={hasPlan}
                                            className={`${styles.pricingCard} ${isSelected({ kind: 'plan', id: plan.id }) && !hasPlan ? styles.selectedCard : ''}`}
                                            aria-pressed={isSelected({ kind: 'plan', id: plan.id }) && !hasPlan}
                                            onClick={() => setSelection({ kind: 'plan', id: plan.id })}
                                        >
                                            <span className={styles.planName}>{plan.name}</span>
                                            <span className={styles.price}>
                                                {formatPrice(plan.amount, plan.currency)}
                                                <span className={styles.unit}> / {plan.interval}</span>
                                            </span>
                                            <span className={styles.perThread}>
                                                {formatThreads(plan.threads_per_month)} threads a {plan.interval}
                                            </span>
                                            {plan.description && <span className={styles.description}>{plan.description}</span>}
                                        </button>
                                    ))}
                                </div>
                            </section>
                        )}

                        <p className={styles.note}>
                            {catalog.tax_inclusive ? 'Prices include VAT. ' : ''}
                            You pay on Stripe. Stripe then takes you to Settings in Epsimo AI Agents, where the
                            threads appear once the payment is confirmed.
                        </p>
                    </>
                )}
            </div>
        </Modal>
    );
};
