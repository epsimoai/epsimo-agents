"use client";

import React, { useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import { api } from '@/lib/api-client';
import { Modal } from '@/components/ui/Modal/Modal';
import { Input } from '@/components/ui/Input/Input';
import { Button } from '@/components/ui/Button/Button';
import styles from './AuthModal.module.css';

// One Epsimo AI account signs in to LeadGenius, ContentGenius and Epsimo AI Agents.
// Accounts are created at the shared sign-up, not in this app.
const SHARED_SIGNUP_URL = 'https://apps.epsimoai.com/?signup=1';

type SignInMethod = 'password' | 'api_key';

interface AuthModalProps {
    isOpen: boolean;
    onClose: () => void;
    onSuccess?: () => void;
    /** @deprecated Sign-in is the only tab; kept so existing callers still type-check. */
    defaultTab?: 'login';
}

export const AuthModal: React.FC<AuthModalProps> = ({
    isOpen,
    onClose,
    onSuccess
}) => {
    // Shared Epsimo AI accounts have no Epsimo AI Agents password: they sign in with an API key.
    const [method, setMethod] = useState<SignInMethod>('password');
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [apiKey, setApiKey] = useState('');
    const [isLoading, setIsLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const { login, loginWithApiKey } = useAuth();

    const chooseMethod = (next: SignInMethod) => {
        setMethod(next);
        setError(null);
    };

    const finish = () => {
        setPassword('');
        setApiKey('');
        if (onSuccess) onSuccess();
        onClose();
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setIsLoading(true);
        setError(null);

        try {
            const response = await api.post('/auth/login', {
                body: { email, password }
            });
            await login(response.jwt_token, response.main_agent_id, response.main_thread_id);
            finish();
        } catch (err: any) {
            console.error('Auth error:', err);
            setError(err.message || 'Failed to sign in. Please check your email and password.');
        } finally {
            setIsLoading(false);
        }
    };

    const handleApiKeySubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setIsLoading(true);
        setError(null);

        try {
            await loginWithApiKey(apiKey);
            finish();
        } catch (err: any) {
            setError(err.message || 'Failed to sign in with this API key.');
        } finally {
            setIsLoading(false);
        }
    };

    const errorAlert = error && (
        <div className={styles.errorAlert}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>
            <span>{error}</span>
        </div>
    );

    return (
        <Modal
            isOpen={isOpen}
            onClose={onClose}
            title="Welcome Back"
            size="sm"
            footer={
                <div className={styles.footer}>
                    <p>
                        No account yet?{' '}
                        <a
                            href={SHARED_SIGNUP_URL}
                            target="_blank"
                            rel="noopener noreferrer"
                            className={styles.signupLink}
                        >
                            Create your free Epsimo AI account
                        </a>
                    </p>
                    <p className={styles.signupNote}>
                        Signed up with your Epsimo AI account? Use an API key from API and access.
                    </p>
                </div>
            }
        >
            <div className={styles.methods} role="tablist" aria-label="Sign-in method">
                <button
                    type="button"
                    role="tab"
                    aria-selected={method === 'password'}
                    className={`${styles.methodBtn} ${method === 'password' ? styles.methodActive : ''}`}
                    onClick={() => chooseMethod('password')}
                >
                    Email and password
                </button>
                <button
                    type="button"
                    role="tab"
                    aria-selected={method === 'api_key'}
                    className={`${styles.methodBtn} ${method === 'api_key' ? styles.methodActive : ''}`}
                    onClick={() => chooseMethod('api_key')}
                >
                    API key
                </button>
            </div>

            {method === 'password' ? (
                <form onSubmit={handleSubmit} className={styles.form}>
                    <Input
                        type="email"
                        label="Email"
                        placeholder="name@example.com"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        required
                        fullWidth
                    />

                    <Input
                        type="password"
                        label="Password"
                        placeholder="••••••••"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        required
                        fullWidth
                        minLength={8}
                    />

                    {errorAlert}

                    <Button
                        type="submit"
                        fullWidth
                        isLoading={isLoading}
                    >
                        Sign In
                    </Button>
                </form>
            ) : (
                <form onSubmit={handleApiKeySubmit} className={styles.form}>
                    <Input
                        type="password"
                        label="Epsimo AI Agents API key"
                        placeholder="epsimo_..."
                        value={apiKey}
                        onChange={(e) => setApiKey(e.target.value)}
                        autoComplete="off"
                        spellCheck={false}
                        required
                        fullWidth
                        hint="Create one in Epsimo AI Agents under API and access. It is kept in memory for this tab only: reloading the page or signing out clears it."
                    />

                    {errorAlert}

                    <Button
                        type="submit"
                        fullWidth
                        isLoading={isLoading}
                    >
                        Sign In with API key
                    </Button>
                </form>
            )}
        </Modal>
    );
};
