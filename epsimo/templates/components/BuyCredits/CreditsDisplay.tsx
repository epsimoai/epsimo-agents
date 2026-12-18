"use client";

// Threads left on the signed-in Epsimo AI Agents account, from GET /billing/status.
// Renders nothing until the balance is known, or when it cannot be read (signed out, a project
// API key, or the API is down). Clicking it opens BuyCreditsModal.

import React, { useCallback, useEffect, useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import { billing, type BillingStatus } from '@/lib/api-client';
import { BuyCreditsModal } from './BuyCreditsModal';
import { formatThreads } from './format';

interface CreditsDisplayProps {
    className?: string;
    variant?: 'simple' | 'full';
}

const OK = '#10b981';
const LOW = '#f59e0b';
const CRITICAL = '#ef4444';

export const CreditsDisplay: React.FC<CreditsDisplayProps> = ({ className, variant = 'simple' }) => {
    const { user, isAuthenticated } = useAuth();
    const [status, setStatus] = useState<BillingStatus | null>(null);
    const [isModalOpen, setIsModalOpen] = useState(false);

    const load = useCallback(async (signal?: AbortSignal) => {
        try {
            const next = await billing.status(signal);
            if (!signal?.aborted) setStatus(next);
        } catch {
            if (!signal?.aborted) setStatus(null);
        }
    }, []);

    useEffect(() => {
        if (!isAuthenticated) {
            setStatus(null);
            return;
        }
        const controller = new AbortController();
        load(controller.signal);
        return () => controller.abort();
    }, [isAuthenticated, user?.user_id, load]);

    if (!isAuthenticated || !status || !(status.thread_max > 0)) {
        return null;
    }

    const used = Math.min(status.thread_counter, status.thread_max);
    const left = Math.max(0, status.thread_max - status.thread_counter);
    const usedShare = used / status.thread_max;
    const isCritical = left <= 0;
    const isLow = !isCritical && usedShare >= 0.9;
    const color = isCritical ? CRITICAL : isLow ? LOW : OK;

    return (
        <>
            <button
                type="button"
                className={className}
                style={{
                    font: 'inherit',
                    padding: '6px 12px',
                    background: 'var(--background-surface-base)',
                    border: '1px solid var(--border-color)',
                    borderRadius: '20px',
                    fontSize: '0.8rem',
                    color: 'var(--text-secondary)',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                    cursor: 'pointer',
                }}
                onClick={() => setIsModalOpen(true)}
                title="Buy more threads"
            >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <circle cx="12" cy="12" r="10"></circle>
                    <path d="M12 2v20"></path>
                    <path d="M2 12h20"></path>
                </svg>

                {variant === 'full' ? (
                    <span style={{ display: 'flex', flexDirection: 'column', gap: '2px', alignItems: 'stretch' }}>
                        <span style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', fontSize: '0.75rem' }}>
                            <span>Threads used</span>
                            <span style={{ fontWeight: 'bold', color: isCritical ? CRITICAL : 'inherit' }}>
                                {formatThreads(used)} / {formatThreads(status.thread_max)}
                            </span>
                        </span>
                        <progress
                            value={used}
                            max={status.thread_max}
                            aria-label="Threads used"
                            style={{ width: '120px', height: '4px', accentColor: color }}
                        />
                    </span>
                ) : (
                    <span>
                        Threads left:{' '}
                        <strong style={{ color: isCritical ? CRITICAL : 'inherit' }}>{formatThreads(left)}</strong>
                    </span>
                )}
                <span
                    style={{
                        fontSize: '0.7rem',
                        background: 'var(--color-primary)',
                        color: 'white',
                        padding: '1px 6px',
                        borderRadius: '8px',
                    }}
                >
                    +
                </span>
            </button>

            <BuyCreditsModal
                isOpen={isModalOpen}
                onClose={() => {
                    setIsModalOpen(false);
                    load();
                }}
            />
        </>
    );
};
