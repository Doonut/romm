/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type ShareLinkSchema = {
    id: number;
    rom_id: number;
    created_at: string;
    /**
     * When the link stops working, or null when it never expires.
     */
    expires_at: (string | null);
    /**
     * When the link was last used to download the rom, updated at most every 5 minutes.
     */
    last_used_at: (string | null);
};

