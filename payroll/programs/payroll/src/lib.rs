use anchor_lang::prelude::*;
use anchor_lang::system_program;

declare_id!("Ad7D2EsEqpQAbrzhXDqNoUybiurBHa8chYHnokpBY5Do");

#[program]
pub mod payroll {
    use super::*;

    pub fn init_contract(
        ctx: Context<InitContract>,
        task_id: u64,
        task_url: String,
        amount: u64,
        vault_authority: Pubkey,
        fee_receiver: Pubkey,
    ) -> Result<()> {
        require!(task_url.len() <= 128, EscrowError::UrlTooLong);
        let state = &mut ctx.accounts.contract_state;
        state.task_id = task_id;
        state.task_url = task_url;
        state.amount = amount;
        state.performer_wallet = ctx.accounts.performer.key();
        state.client_wallet = Pubkey::default();
        state.vault_authority = vault_authority;
        state.fee_receiver = fee_receiver;
        state.advance_share = 30;
        state.payment_share = 60;
        state.service_share = 10;
        state.status = ContractStatus::Created;
        state.performer_signed = false;
        state.dispute_deadline = 0;
        state.bump = ctx.bumps.contract_state;
        Ok(())
    }

    pub fn fund_contract(ctx: Context<FundContract>) -> Result<()> {
        let state = &mut ctx.accounts.contract_state;
        require!(state.status == ContractStatus::Created, EscrowError::InvalidStatus);
        
        state.client_wallet = ctx.accounts.client.key();
        state.status = ContractStatus::Funded;

        let cpi_context = CpiContext::new(
            ctx.accounts.system_program.key(),
            system_program::Transfer {
                from: ctx.accounts.client.to_account_info(),
                to: ctx.accounts.vault.to_account_info(),
            },
        );
        system_program::transfer(cpi_context, state.amount)?;

        Ok(())
    }

    pub fn start_work(ctx: Context<StartWork>) -> Result<()> {
        let state = &mut ctx.accounts.contract_state;
        require!(state.status == ContractStatus::Funded, EscrowError::InvalidStatus);
        require!(ctx.accounts.vault_authority.key() == state.vault_authority, EscrowError::Unauthorized);

        state.status = ContractStatus::Active;

        let advance_amount = (state.amount.checked_mul(state.advance_share as u64).unwrap())
            .checked_div(100).unwrap();

        let contract_key = state.key();
        let bump = ctx.bumps.vault;
        let seeds = &[
            b"vault",
            contract_key.as_ref(),
            &[bump],
        ];
        let signer_seeds = &[&seeds[..]];

        system_program::transfer(
            CpiContext::new_with_signer(
                ctx.accounts.system_program.key(),
                system_program::Transfer {
                    from: ctx.accounts.vault.to_account_info(),
                    to: ctx.accounts.performer.to_account_info(),
                },
                signer_seeds,
            ),
            advance_amount,
        )?;

        Ok(())
    }

    pub fn submit_work(ctx: Context<SubmitWork>) -> Result<()> {
        let state = &mut ctx.accounts.contract_state;
        require!(state.status == ContractStatus::Active, EscrowError::InvalidStatus);
        require!(ctx.accounts.performer.key() == state.performer_wallet, EscrowError::Unauthorized);

        state.performer_signed = true;
        // 48 hours = 172800 seconds
        state.dispute_deadline = Clock::get()?.unix_timestamp + 172800;
        state.status = ContractStatus::PendingApproval;

        Ok(())
    }

    pub fn approve_contract(ctx: Context<ApproveContract>) -> Result<()> {
        let state = &ctx.accounts.contract_state;
        require!(state.status == ContractStatus::PendingApproval, EscrowError::InvalidStatus);
        require!(ctx.accounts.client.key() == state.client_wallet, EscrowError::Unauthorized);
        require!(ctx.accounts.fee_receiver.key() == state.fee_receiver, EscrowError::Unauthorized);
        require!(ctx.accounts.performer.key() == state.performer_wallet, EscrowError::Unauthorized);

        let final_payment = (state.amount.checked_mul(state.payment_share as u64).unwrap())
            .checked_div(100).unwrap();
        let service_fee = (state.amount.checked_mul(state.service_share as u64).unwrap())
            .checked_div(100).unwrap();
        let remaining_vault = ctx.accounts.vault.to_account_info().lamports();

        let contract_key = state.key();
        let bump = ctx.bumps.vault;
        let seeds = &[
            b"vault",
            contract_key.as_ref(),
            &[bump],
        ];
        let signer_seeds = &[&seeds[..]];

        system_program::transfer(
            CpiContext::new_with_signer(
                ctx.accounts.system_program.key(),
                system_program::Transfer {
                    from: ctx.accounts.vault.to_account_info(),
                    to: ctx.accounts.performer.to_account_info(),
                },
                signer_seeds,
            ),
            final_payment,
        )?;

        system_program::transfer(
            CpiContext::new_with_signer(
                ctx.accounts.system_program.key(),
                system_program::Transfer {
                    from: ctx.accounts.vault.to_account_info(),
                    to: ctx.accounts.fee_receiver.to_account_info(),
                },
                signer_seeds,
            ),
            service_fee,
        )?;

        let new_remaining = ctx.accounts.vault.to_account_info().lamports();
        if new_remaining > 0 {
            system_program::transfer(
                CpiContext::new_with_signer(
                    ctx.accounts.system_program.key(),
                    system_program::Transfer {
                        from: ctx.accounts.vault.to_account_info(),
                        to: ctx.accounts.performer.to_account_info(),
                    },
                    signer_seeds,
                ),
                new_remaining,
            )?;
        }

        Ok(())
    }

    pub fn claim_timeout(ctx: Context<ClaimTimeout>) -> Result<()> {
        let state = &ctx.accounts.contract_state;
        require!(state.status == ContractStatus::PendingApproval, EscrowError::InvalidStatus);
        require!(state.performer_signed, EscrowError::InvalidStatus);
        require!(ctx.accounts.performer.key() == state.performer_wallet, EscrowError::Unauthorized);
        require!(ctx.accounts.fee_receiver.key() == state.fee_receiver, EscrowError::Unauthorized);
        require!(Clock::get()?.unix_timestamp >= state.dispute_deadline, EscrowError::TimeoutNotReached);

        let final_payment = (state.amount.checked_mul(state.payment_share as u64).unwrap())
            .checked_div(100).unwrap();
        let service_fee = (state.amount.checked_mul(state.service_share as u64).unwrap())
            .checked_div(100).unwrap();
        let remaining_vault = ctx.accounts.vault.to_account_info().lamports();

        let contract_key = state.key();
        let bump = ctx.bumps.vault;
        let seeds = &[
            b"vault",
            contract_key.as_ref(),
            &[bump],
        ];
        let signer_seeds = &[&seeds[..]];

        system_program::transfer(
            CpiContext::new_with_signer(
                ctx.accounts.system_program.key(),
                system_program::Transfer {
                    from: ctx.accounts.vault.to_account_info(),
                    to: ctx.accounts.performer.to_account_info(),
                },
                signer_seeds,
            ),
            final_payment,
        )?;

        system_program::transfer(
            CpiContext::new_with_signer(
                ctx.accounts.system_program.key(),
                system_program::Transfer {
                    from: ctx.accounts.vault.to_account_info(),
                    to: ctx.accounts.fee_receiver.to_account_info(),
                },
                signer_seeds,
            ),
            service_fee,
        )?;

        let new_remaining = ctx.accounts.vault.to_account_info().lamports();
        if new_remaining > 0 {
            system_program::transfer(
                CpiContext::new_with_signer(
                    ctx.accounts.system_program.key(),
                    system_program::Transfer {
                        from: ctx.accounts.vault.to_account_info(),
                        to: ctx.accounts.performer.to_account_info(),
                    },
                    signer_seeds,
                ),
                new_remaining,
            )?;
        }

        Ok(())
    }

    pub fn open_dispute(ctx: Context<OpenDispute>) -> Result<()> {
        let state = &mut ctx.accounts.contract_state;
        require!(state.status == ContractStatus::PendingApproval, EscrowError::InvalidStatus);
        require!(ctx.accounts.client.key() == state.client_wallet, EscrowError::Unauthorized);
        require!(Clock::get()?.unix_timestamp < state.dispute_deadline, EscrowError::DeadlinePassed);

        state.status = ContractStatus::Disputed;
        Ok(())
    }

    pub fn resolve_dispute(ctx: Context<ResolveDispute>, client_amount: u64, performer_amount: u64) -> Result<()> {
        let state = &ctx.accounts.contract_state;
        require!(state.status == ContractStatus::Disputed, EscrowError::InvalidStatus);
        require!(ctx.accounts.vault_authority.key() == state.vault_authority, EscrowError::Unauthorized);
        require!(ctx.accounts.client.key() == state.client_wallet, EscrowError::Unauthorized);
        require!(ctx.accounts.performer.key() == state.performer_wallet, EscrowError::Unauthorized);

        let vault_balance = ctx.accounts.vault.to_account_info().lamports();
        require!(client_amount.checked_add(performer_amount).unwrap() <= vault_balance, EscrowError::InsufficientFunds);

        let contract_key = state.key();
        let bump = ctx.bumps.vault;
        let seeds = &[
            b"vault",
            contract_key.as_ref(),
            &[bump],
        ];
        let signer_seeds = &[&seeds[..]];

        if client_amount > 0 {
            system_program::transfer(
                CpiContext::new_with_signer(
                    ctx.accounts.system_program.key(),
                    system_program::Transfer {
                        from: ctx.accounts.vault.to_account_info(),
                        to: ctx.accounts.client.to_account_info(),
                    },
                    signer_seeds,
                ),
                client_amount,
            )?;
        }

        if performer_amount > 0 {
            system_program::transfer(
                CpiContext::new_with_signer(
                    ctx.accounts.system_program.key(),
                    system_program::Transfer {
                        from: ctx.accounts.vault.to_account_info(),
                        to: ctx.accounts.performer.to_account_info(),
                    },
                    signer_seeds,
                ),
                performer_amount,
            )?;
        }

        let new_remaining = ctx.accounts.vault.to_account_info().lamports();
        if new_remaining > 0 {
            system_program::transfer(
                CpiContext::new_with_signer(
                    ctx.accounts.system_program.key(),
                    system_program::Transfer {
                        from: ctx.accounts.vault.to_account_info(),
                        to: ctx.accounts.client.to_account_info(),
                    },
                    signer_seeds,
                ),
                new_remaining,
            )?;
        }

        Ok(())
    }

    pub fn cancel_contract(ctx: Context<CancelContract>) -> Result<()> {
        let state = &ctx.accounts.contract_state;
        require!(state.status == ContractStatus::Funded, EscrowError::InvalidStatus);
        require!(ctx.accounts.vault_authority.key() == state.vault_authority, EscrowError::Unauthorized);
        require!(ctx.accounts.client.key() == state.client_wallet, EscrowError::Unauthorized);

        let contract_key = state.key();
        let bump = ctx.bumps.vault;
        let seeds = &[
            b"vault",
            contract_key.as_ref(),
            &[bump],
        ];
        let signer_seeds = &[&seeds[..]];

        let new_remaining = ctx.accounts.vault.to_account_info().lamports();
        if new_remaining > 0 {
            system_program::transfer(
                CpiContext::new_with_signer(
                    ctx.accounts.system_program.key(),
                    system_program::Transfer {
                        from: ctx.accounts.vault.to_account_info(),
                        to: ctx.accounts.client.to_account_info(),
                    },
                    signer_seeds,
                ),
                new_remaining,
            )?;
        }

        Ok(())
    }
}

#[derive(Accounts)]
#[instruction(task_id: u64)]
pub struct InitContract<'info> {
    #[account(
        init,
        payer = performer,
        space = 300,
        seeds = [b"contract", task_id.to_le_bytes().as_ref()],
        bump
    )]
    pub contract_state: Account<'info, ContractState>,
    #[account(mut)]
    pub performer: Signer<'info>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct FundContract<'info> {
    #[account(mut)]
    pub contract_state: Account<'info, ContractState>,
    /// CHECK: Safe as it's just a PDA used as vault
    #[account(
        mut,
        seeds = [b"vault", contract_state.key().as_ref()],
        bump
    )]
    pub vault: SystemAccount<'info>,
    #[account(mut)]
    pub client: Signer<'info>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct StartWork<'info> {
    #[account(mut)]
    pub contract_state: Account<'info, ContractState>,
    /// CHECK: Vault PDA
    #[account(
        mut,
        seeds = [b"vault", contract_state.key().as_ref()],
        bump
    )]
    pub vault: SystemAccount<'info>,
    pub vault_authority: Signer<'info>,
    /// CHECK: Verified in logic and is system account
    #[account(mut)]
    pub performer: SystemAccount<'info>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct SubmitWork<'info> {
    #[account(mut)]
    pub contract_state: Account<'info, ContractState>,
    pub performer: Signer<'info>,
}

#[derive(Accounts)]
pub struct ApproveContract<'info> {
    #[account(
        mut,
        close = performer
    )]
    pub contract_state: Account<'info, ContractState>,
    /// CHECK: Vault PDA
    #[account(
        mut,
        seeds = [b"vault", contract_state.key().as_ref()],
        bump
    )]
    pub vault: SystemAccount<'info>,
    #[account(mut)]
    pub client: Signer<'info>,
    /// CHECK: Address checked in logic
    #[account(mut)]
    pub performer: SystemAccount<'info>,
    /// CHECK: Address checked in logic
    #[account(mut)]
    pub fee_receiver: SystemAccount<'info>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct ClaimTimeout<'info> {
    #[account(
        mut,
        close = performer
    )]
    pub contract_state: Account<'info, ContractState>,
    /// CHECK: Vault PDA
    #[account(
        mut,
        seeds = [b"vault", contract_state.key().as_ref()],
        bump
    )]
    pub vault: SystemAccount<'info>,
    #[account(mut)]
    pub performer: Signer<'info>,
    /// CHECK: Address checked in logic
    #[account(mut)]
    pub fee_receiver: SystemAccount<'info>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct OpenDispute<'info> {
    #[account(mut)]
    pub contract_state: Account<'info, ContractState>,
    pub client: Signer<'info>,
}

#[derive(Accounts)]
pub struct ResolveDispute<'info> {
    #[account(
        mut,
        close = client
    )]
    pub contract_state: Account<'info, ContractState>,
    /// CHECK: Vault PDA
    #[account(
        mut,
        seeds = [b"vault", contract_state.key().as_ref()],
        bump
    )]
    pub vault: SystemAccount<'info>,
    pub vault_authority: Signer<'info>,
    /// CHECK: Address checked in logic
    #[account(mut)]
    pub client: SystemAccount<'info>,
    /// CHECK: Address checked in logic
    #[account(mut)]
    pub performer: SystemAccount<'info>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct CancelContract<'info> {
    #[account(
        mut,
        close = client
    )]
    pub contract_state: Account<'info, ContractState>,
    /// CHECK: Vault PDA
    #[account(
        mut,
        seeds = [b"vault", contract_state.key().as_ref()],
        bump
    )]
    pub vault: SystemAccount<'info>,
    pub vault_authority: Signer<'info>,
    /// CHECK: Address checked in logic
    #[account(mut)]
    pub client: SystemAccount<'info>,
    pub system_program: Program<'info, System>,
}

#[account]
pub struct ContractState {
    pub task_id: u64,
    pub task_url: String, // length 128
    pub amount: u64,
    pub performer_wallet: Pubkey,
    pub client_wallet: Pubkey,
    pub vault_authority: Pubkey,
    pub fee_receiver: Pubkey,
    pub advance_share: u8,
    pub payment_share: u8,
    pub service_share: u8,
    pub status: ContractStatus,
    pub performer_signed: bool,
    pub dispute_deadline: i64,
    pub bump: u8,
}

#[derive(AnchorSerialize, AnchorDeserialize, Clone, PartialEq, Eq)]
pub enum ContractStatus {
    Created,
    Funded,
    Active,
    PendingApproval,
    Disputed,
}

#[error_code]
pub enum EscrowError {
    #[msg("Url too long")]
    UrlTooLong,
    #[msg("Invalid contract status")]
    InvalidStatus,
    #[msg("Unauthorized signer or account")]
    Unauthorized,
    #[msg("Timeout deadline not reached")]
    TimeoutNotReached,
    #[msg("Dispute deadline passed")]
    DeadlinePassed,
    #[msg("Insufficient funds in vault")]
    InsufficientFunds,
}
